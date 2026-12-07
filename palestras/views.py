import logging

from django.conf import settings
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.http import HttpResponse, JsonResponse, Http404
from django.utils.html import escape

logger = logging.getLogger("palestras")

from .db_functions import strip_accents
from .models import AudioTrack, Author, Palestra

FRONTEND_INDEX = settings.BASE_DIR / "static" / "frontend" / "index.html"

SITE_URL = "https://irdin.multilanguage.xyz/"
SITE_TITLE = "IRDIN - Pesquisa de Palestras"
SITE_DESCRIPTION = "Pesquise e explore palestras da comunidade Figueira"


def _og_tags(url, title, description):
    return (
        f'    <meta property="og:type" content="website" />\n'
        f'    <meta property="og:url" content="{escape(url)}" />\n'
        f'    <meta property="og:title" content="{escape(title)}" />\n'
        f'    <meta property="og:description" content="{escape(description)}" />'
    )


def _inject_og(url, title, description):
    meta_desc = f'    <meta name="description" content="{escape(description)}" />' if description else ""
    verification = getattr(settings, "GOOGLE_SITE_VERIFICATION", "")
    google_tag = f'    <meta name="google-site-verification" content="{verification}" />' if verification else ""
    gtag_id = getattr(settings, "GOOGLE_TAG_ID", "")
    gtag_scripts = (
        f'<script async src="https://www.googletagmanager.com/gtag/js?id={gtag_id}"></script>\n'
        f'<script>\n'
        f'  window.dataLayer = window.dataLayer || [];\n'
        f'  function gtag(){{dataLayer.push(arguments);}}\n'
        f'  gtag("js", new Date());\n'
        f'  gtag("config", "{gtag_id}");\n'
        f'</script>'
    ) if gtag_id else ""
    html = FRONTEND_INDEX.read_text()
    html = html.replace("<!-- META_DESCRIPTION -->", meta_desc, 1)
    html = html.replace("<!-- OG_TAGS -->", _og_tags(url, title, description), 1)
    html = html.replace("<!-- GOOGLE_VERIFICATION -->", google_tag, 1)
    html = html.replace("<!-- GOOGLE_TAG -->", gtag_scripts, 1)
    return html


def _author_data(author):
    photo = str(author.photo) if author.photo else None
    if photo:
        photo_url = photo if photo.startswith('/') else f"/media/{photo}"
    else:
        photo_url = None
    return {
        "name": author.name,
        "photo_url": photo_url,
    }


def _find_snippet(text, words, max_len=200, normalized=None):
    """Return a snippet of text around the first matching word."""
    if normalized is None or len(normalized) != len(text):
        normalized = strip_accents(text)
    best_idx = -1
    for w in words:
        idx = normalized.find(strip_accents(w))
        if idx != -1:
            best_idx = idx
            break
    if best_idx == -1:
        return None
    start = max(0, best_idx - max_len // 2)
    end = min(len(text), start + max_len)
    snippet = text[start:end]
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    return snippet


def authors_list(request):
    authors = Author.objects.order_by("name").values("name", "slug")
    return JsonResponse({"authors": list(authors)})


def languages_list(request):
    raw = (
        Palestra.objects.exclude(language__isnull=True)
        .exclude(language="")
        .values_list("language", flat=True)
    )
    langs = set()
    for val in raw:
        for lang in val.split(","):
            lang = lang.strip()
            if lang:
                langs.add(lang)
    return JsonResponse({"languages": sorted(langs)})


def _split_csv_field(field_name):
    raw = (
        Palestra.objects.exclude(**{f"{field_name}__isnull": True})
        .exclude(**{field_name: ""})
        .values_list(field_name, flat=True)
    )
    values = set()
    for val in raw:
        for item in val.split(","):
            item = item.strip()
            if item:
                values.add(item)
    return sorted(values)


def categories_list(request):
    return JsonResponse({"categories": _split_csv_field("categories")})


def palestra_detail(request, slug):
    logger.info("palestra_detail slug=%s ip=%s", slug, request.META.get("REMOTE_ADDR"))
    try:
        p = Palestra.objects.prefetch_related("authors", "tracks").get(slug=slug)
    except Palestra.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)

    tracks = []
    for t in p.tracks.all():
        if t.local_path:
            audio_url = f"/media/{t.local_path}"
        else:
            audio_url = t.mp3_url
        tracks.append({
            "id": t.id,
            "name": t.name,
            "audio_url": audio_url,
            "transcription_timecoded": t.transcription_timecoded,
        })

    return JsonResponse({
        "id": p.id,
        "title": p.title,
        "slug": p.slug,
        "url": p.url,
        "description": p.description,
        "categories": p.categories,
        "tags": p.tags,
        "language": p.language,
        "authors": [_author_data(a) for a in p.authors.all()],
        "tracks": tracks,
    })


def palestra_page(request, slug):
    """Serve index.html with Open Graph meta tags for link previews."""
    try:
        p = Palestra.objects.prefetch_related("authors").get(slug=slug)
        author_names = ", ".join(a.name for a in p.authors.all())
        title = f"{author_names} - {p.title}" if author_names else p.title
        description = p.description[:200].strip() if p.description else ""
        url = request.build_absolute_uri()
    except Palestra.DoesNotExist:
        title, description, url = SITE_TITLE, SITE_DESCRIPTION, SITE_URL

    return HttpResponse(_inject_og(url, title, description), content_type="text/html")


def search(request):
    logger.info("search query=%s params=%s", request.GET.urlencode(), request.META.get("REMOTE_ADDR"))
    query = request.GET.get("q", "").strip()
    page = int(request.GET.get("page", 1))
    per_page = 20
    author_slugs = request.GET.getlist("author")
    selected_languages = request.GET.getlist("language")
    selected_categories = request.GET.getlist("category")

    if not query and not author_slugs and not selected_languages and not selected_categories:
        return JsonResponse({"results": [], "total": 0, "page": 1, "pages": 1})

    words = query.split() if query else []
    fields = request.GET.getlist("fields")

    PALESTRA_FIELDS = ("title", "description", "categories", "tags")
    TRACK_FIELDS = ("track_name", "transcriptions")
    all_fields = PALESTRA_FIELDS + TRACK_FIELDS
    active_fields = [f for f in all_fields if f in fields] if fields else list(all_fields)

    track_qs = AudioTrack.objects.only("id", "palestra_id", "name", "transcription", "transcription_search")
    qs = Palestra.objects.prefetch_related("authors", Prefetch("tracks", queryset=track_qs))

    for word in words:
        norm = strip_accents(word)
        word_q = Q()
        for field in active_fields:
            if field in PALESTRA_FIELDS:
                word_q |= Q(**{f"{field}__unaccent_icontains": word})
        # Track matches use correlated EXISTS instead of joins: one join per word
        # multiplies rows (tracks^words) and forces a DISTINCT over the result.
        track_q = Q()
        if "track_name" in active_fields:
            track_q |= Q(name__unaccent_icontains=word)
        if "transcriptions" in active_fields:
            # transcription_search is already lowercased and unaccented.
            track_q |= Q(transcription_search__contains=norm)
        if track_q:
            word_q |= Q(Exists(AudioTrack.objects.filter(track_q, palestra=OuterRef("pk"))))
        qs = qs.filter(word_q)

    if author_slugs:
        qs = qs.filter(authors__slug__in=author_slugs)

    if selected_languages:
        selected_set = set(selected_languages)
        all_raw = (
            Palestra.objects.exclude(language__isnull=True)
            .exclude(language="")
            .values_list("language", flat=True)
            .distinct()
        )
        matching_raw = {
            raw for raw in all_raw
            if {p.strip() for p in raw.split(",")} & selected_set
        }
        qs = qs.filter(language__in=matching_raw) if matching_raw else qs.none()

    for selected, field in ((selected_categories, "categories"),):
        if selected:
            selected_set = set(selected)
            all_raw = Palestra.objects.exclude(**{f"{field}__isnull": True}).exclude(**{field: ""}).values_list(field, flat=True).distinct()
            matching_raw = {raw for raw in all_raw if {v.strip() for v in raw.split(",")} & selected_set}
            qs = qs.filter(**{f"{field}__in": matching_raw}) if matching_raw else qs.none()

    qs = qs.distinct().order_by("id")
    total = qs.count()
    pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, pages))
    offset = (page - 1) * per_page

    search_transcriptions = "transcriptions" in active_fields
    search_track_name = "track_name" in active_fields

    results = []
    for p in qs[offset : offset + per_page]:
        transcription_snippets = []
        matching_track_names = []
        for track in p.tracks.all():
            has_transcription_snippet = False
            if search_transcriptions and track.transcription:
                snippet = _find_snippet(track.transcription, words, normalized=track.transcription_search)
                if snippet:
                    has_transcription_snippet = True
                    transcription_snippets.append(
                        {"track_name": track.name, "snippet": snippet}
                    )
            if search_track_name and not has_transcription_snippet and words and all(
                strip_accents(word.lower()) in strip_accents(track.name.lower()) for word in words
            ):
                matching_track_names.append(track.name)

        results.append(
            {
                "id": p.id,
                "title": p.title,
                "slug": p.slug,
                "url": p.url,
                "description": p.description,
                "categories": p.categories,
                "tags": p.tags,
                "language": p.language,
                "authors": [_author_data(a) for a in p.authors.all()],
                "track_count": len(p.tracks.all()),
                "matching_track_names": matching_track_names,
                "transcription_snippets": transcription_snippets,
            }
        )

    return JsonResponse(
        {"results": results, "total": total, "page": page, "pages": pages}
    )
