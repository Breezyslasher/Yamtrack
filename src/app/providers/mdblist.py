import logging

import requests
from django.conf import settings
from django.core.cache import cache

from app.models import MediaTypes, Sources
from app.providers import services

logger = logging.getLogger(__name__)
PROVIDER = "mdblist"
base_url = "https://api.mdblist.com"
ATTRIBUTION = "Data via MDBList"
ATTRIBUTION_URL = "https://mdblist.com"

# MDBList ids and media types of each Yamtrack source and media type
LOOKUPS = {
    (MediaTypes.MOVIE.value, Sources.TMDB.value): ("tmdb", "movie"),
    (MediaTypes.TV.value, Sources.TMDB.value): ("tmdb", "show"),
    (MediaTypes.ANIME.value, Sources.MAL.value): ("mal", "any"),
}

# Display names of the MDBList rating sources, unknown ones keep their key
SOURCE_NAMES = {
    "imdb": "IMDb",
    "tmdb": "TMDB",
    "trakt": "Trakt",
    "letterboxd": "Letterboxd",
    "tomatoes": "Rotten Tomatoes",
    "popcorn": "Rotten Tomatoes Audience",
    "metacritic": "Metacritic",
    "metacriticuser": "Metacritic User",
    "rogerebert": "Roger Ebert",
    "myanimelist": "MyAnimeList",
}


# How the value of each source reads, unknown ones show their 0 to 100 score
SOURCE_SCALES = {
    "imdb": "/10",
    "tmdb": "%",
    "trakt": "%",
    "letterboxd": "/5",
    "tomatoes": "%",
    "popcorn": "%",
    "metacritic": "/100",
    "metacriticuser": "/10",
    "rogerebert": "/4",
    "myanimelist": "/10",
}

# Websites of the rating sources whose MDBList url is a path on them
SOURCE_SITES = {
    "tomatoes": "https://www.rottentomatoes.com",
    "popcorn": "https://www.rottentomatoes.com",
    "letterboxd": "https://letterboxd.com",
}


def is_enabled():
    """Return whether an MDBList API key is configured."""
    return bool(settings.MDBLIST_API)


def supports(media_type, source):
    """Return whether MDBList has ratings for the media type and source."""
    return (media_type, source) in LOOKUPS


def get_media(media_type, source, media_id):
    """Return the raw MDBList item of a media, empty if MDBList doesn't know it."""
    id_provider, mdblist_type = LOOKUPS[(media_type, source)]
    cache_key = f"{PROVIDER}_{id_provider}_{mdblist_type}_{media_id}"
    data = cache.get(cache_key)

    if data is None:
        try:
            response = requests.get(
                f"{base_url}/{id_provider}/{mdblist_type}/{media_id}/",
                # MDBList only takes API keys as a query parameter
                params={"apikey": settings.MDBLIST_API},
                timeout=settings.REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.HTTPError as error:
            if error.response.status_code != requests.codes.not_found:
                # The error has the response, so its URL with the key isn't logged
                raise services.ProviderAPIError(PROVIDER, error) from None
            data = {}
        except (requests.exceptions.RequestException, ValueError):
            # Connection errors print the URL, and so the API key: log without it
            logger.warning("Could not get the MDBList ratings of %s", cache_key)
            msg = "Could not connect to MDBList"
            raise services.ProviderAPIError(
                PROVIDER,
                requests.exceptions.ConnectionError(msg),
            ) from None

        cache.set(cache_key, data)

    return data


def rating_url(source_key, url, item):
    """Return the full link of a rating on its site, None when unknown.

    MDBList gives a path on the site (``/m/matrix``), a slug or an unrelated
    number, so the link is built from the path or from the ids of the item.
    """
    ids = item.get("ids") or {}
    is_show = item.get("type") == "show"
    path = url if isinstance(url, str) and url else None
    if path and path.startswith(("https://", "http://")):
        link = path
    elif source_key in SOURCE_SITES and path:
        link = SOURCE_SITES[source_key] + "/" + path.lstrip("/")
    elif source_key == "metacritic" and path:
        kind = "tv" if is_show else "movie"
        link = f"https://www.metacritic.com/{kind}/{path.strip('/')}/"
    elif source_key == "rogerebert" and path:
        link = f"https://www.rogerebert.com/reviews/{path.strip('/')}"
    elif source_key == "imdb" and ids.get("imdb"):
        link = f"https://www.imdb.com/title/{ids['imdb']}/"
    elif source_key == "tmdb" and ids.get("tmdb"):
        kind = "tv" if is_show else "movie"
        link = f"https://www.themoviedb.org/{kind}/{ids['tmdb']}"
    elif source_key == "myanimelist" and ids.get("mal"):
        link = f"https://myanimelist.net/anime/{ids['mal']}"
    else:
        link = None
    return link


def media_ratings(media_type, source, media_id):
    """Return the ratings of a media from every source MDBList has."""
    item = get_media(media_type, source, media_id)
    ratings = []
    for rating in item.get("ratings") or []:
        source_key = rating.get("source")
        value = rating.get("value")
        score = rating.get("score")
        # Sources without data for the media come with empty values
        if not source_key or (value is None and score is None):
            continue
        ratings.append(
            {
                "source": source_key,
                "name": SOURCE_NAMES.get(source_key, source_key),
                "value": value,
                "score": score,
                "votes": rating.get("votes"),
                "url": rating_url(source_key, rating.get("url"), item),
            },
        )
    return ratings


def display_value(rating):
    """Return the value of a rating as it reads on its site, like 83% or 8.7/10."""
    scale = SOURCE_SCALES.get(rating["source"])
    value = rating["value"] if scale else rating["score"]
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value}{scale or '%'}"
