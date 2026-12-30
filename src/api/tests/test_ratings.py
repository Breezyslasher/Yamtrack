from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import override_settings

from app.models import MediaTypes, Sources
from app.providers import mdblist

from .base import YamtrackApiTestCase

# Trimmed from a real MDBList response
MDBLIST_MOVIE = {
    "title": "The Matrix",
    "type": "movie",
    "ids": {"imdb": "tt0133093", "trakt": 481, "tmdb": 603, "mal": None},
    "ratings": [
        {"source": "imdb", "value": 8.7, "score": 87, "votes": 2303847, "url": 262},
        {
            "source": "metacritic",
            "value": 73,
            "score": 73,
            "votes": 36,
            "url": "/the-matrix",
        },
        {
            "source": "metacriticuser",
            "value": None,
            "score": None,
            "votes": None,
            "url": None,
        },
        {"source": "trakt", "value": 87, "score": 87, "votes": 64178, "url": None},
        {
            "source": "tomatoes",
            "value": 83,
            "score": 83,
            "votes": 209,
            "url": "/m/matrix",
            "fresh": 1,
        },
        {
            "source": "popcorn",
            "value": 85,
            "score": 85,
            "votes": 250000,
            "url": "/m/matrix",
        },
        {"source": "tmdb", "value": 82, "score": 82, "votes": 29675, "url": None},
        {
            "source": "letterboxd",
            "value": 4.2,
            "score": 84,
            "votes": 3309406,
            "url": "/film/the-matrix/",
        },
        {
            "source": "rogerebert",
            "value": 3.0,
            "score": None,
            "votes": None,
            "url": "the-matrix-1999",
        },
        {
            "source": "myanimelist",
            "value": None,
            "score": None,
            "votes": None,
            "url": None,
        },
        {"source": "newsite", "value": 4, "score": 80, "votes": 10, "url": "/x"},
    ],
}


def mdblist_response(data, status_code=200):
    """Return a fake requests response from MDBList."""
    response = Mock(status_code=status_code)
    response.json.return_value = data
    if status_code >= 400:  # noqa: PLR2004
        http_response = requests.Response()
        http_response.status_code = status_code
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            response=http_response,
        )
    return response


class MediaRatingsTests(YamtrackApiTestCase):
    """Test the media ratings endpoint."""

    def setUp(self):
        """Clear the cached MDBList responses."""
        super().setUp()
        cache.clear()

    def get_ratings(
        self, media_type=MediaTypes.MOVIE.value, source="tmdb", media_id=603
    ):
        """Call the ratings endpoint."""
        return self.call_api(
            "get",
            "api_media_ratings",
            args=(media_type, source, media_id),
            headers=self.auth_headers,
        )

    @override_settings(MDBLIST_API="key")
    @patch("app.providers.mdblist.requests.get")
    def test_movie_ratings(self, mock_get):
        """Ratings come from MDBList, without the sources that have no data."""
        mock_get.return_value = mdblist_response(MDBLIST_MOVIE)

        response = self.get_ratings()

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["attribution"], "Data via MDBList")
        self.assertEqual(payload["attribution_url"], "https://mdblist.com")
        self.assertEqual(
            [
                (r["source"], r["name"], r["value"], r["score"], r["url"])
                for r in payload["ratings"]
            ],
            [
                ("imdb", "IMDb", 8.7, 87, "https://www.imdb.com/title/tt0133093/"),
                (
                    "metacritic",
                    "Metacritic",
                    73,
                    73,
                    "https://www.metacritic.com/movie/the-matrix/",
                ),
                ("trakt", "Trakt", 87, 87, None),
                (
                    "tomatoes",
                    "Rotten Tomatoes",
                    83,
                    83,
                    "https://www.rottentomatoes.com/m/matrix",
                ),
                (
                    "popcorn",
                    "Rotten Tomatoes Audience",
                    85,
                    85,
                    "https://www.rottentomatoes.com/m/matrix",
                ),
                ("tmdb", "TMDB", 82, 82, "https://www.themoviedb.org/movie/603"),
                (
                    "letterboxd",
                    "Letterboxd",
                    4.2,
                    84,
                    "https://letterboxd.com/film/the-matrix/",
                ),
                (
                    "rogerebert",
                    "Roger Ebert",
                    3.0,
                    None,
                    "https://www.rogerebert.com/reviews/the-matrix-1999",
                ),
                ("newsite", "newsite", 4, 80, None),
            ],
        )
        url = mock_get.call_args.args[0]
        self.assertEqual(url, "https://api.mdblist.com/tmdb/movie/603/")
        self.assertEqual(mock_get.call_args.kwargs["params"], {"apikey": "key"})

    @override_settings(MDBLIST_API="key")
    @patch("app.providers.mdblist.requests.get")
    def test_tv_and_anime_lookups(self, mock_get):
        """TV series are looked up as shows, anime by their MAL id."""
        mock_get.return_value = mdblist_response(MDBLIST_MOVIE)

        self.get_ratings(MediaTypes.TV.value, Sources.TMDB.value, 1396)
        self.get_ratings(MediaTypes.ANIME.value, Sources.MAL.value, 1)

        self.assertEqual(
            [call.args[0] for call in mock_get.call_args_list],
            [
                "https://api.mdblist.com/tmdb/show/1396/",
                "https://api.mdblist.com/mal/any/1/",
            ],
        )

    @override_settings(MDBLIST_API="key")
    @patch("app.providers.mdblist.requests.get")
    def test_ratings_are_cached(self, mock_get):
        """A second request doesn't call MDBList again."""
        mock_get.return_value = mdblist_response(MDBLIST_MOVIE)

        self.get_ratings()
        response = self.get_ratings()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["ratings"]), 9)
        mock_get.assert_called_once()

    @override_settings(MDBLIST_API="")
    @patch("app.providers.mdblist.requests.get")
    def test_disabled_without_key(self, mock_get):
        """Without an API key the endpoint answers with no ratings."""
        response = self.get_ratings()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["enabled"])
        self.assertEqual(response.json()["ratings"], [])
        mock_get.assert_not_called()

    @override_settings(MDBLIST_API="key")
    @patch("app.providers.mdblist.requests.get")
    def test_unknown_media_has_no_ratings(self, mock_get):
        """A media MDBList doesn't know has no ratings."""
        mock_get.return_value = mdblist_response({"error": "Not found"}, 404)

        response = self.get_ratings()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ratings"], [])

    @override_settings(MDBLIST_API="secret-key")
    @patch("app.providers.mdblist.requests.get")
    def test_connection_error_hides_the_key(self, mock_get):
        """A connection error, whose message has the URL, doesn't leak the key."""
        mock_get.side_effect = requests.exceptions.ConnectionError(
            "Max retries exceeded with url: /tmdb/movie/603/?apikey=secret-key",
        )

        with (
            self.assertLogs("app.providers", level="WARNING") as logs,
            self.assertRaises(mdblist.services.ProviderAPIError) as context,
        ):
            mdblist.get_media(MediaTypes.MOVIE.value, Sources.TMDB.value, 603)

        self.assertNotIn("secret-key", str(context.exception))
        self.assertIsNone(context.exception.__cause__)
        self.assertTrue(context.exception.__suppress_context__)
        self.assertNotIn("secret-key", "\n".join(logs.output))

    def test_unsupported_media_type(self):
        """Ratings are only for movies, tv series and anime."""
        response = self.get_ratings(MediaTypes.GAME.value, Sources.IGDB.value, 1)

        self.assertEqual(response.status_code, 400)

    def test_unsupported_source(self):
        """Anime ratings are looked up by MAL id only."""
        response = self.get_ratings(MediaTypes.MOVIE.value, Sources.MANUAL.value, 1)

        self.assertEqual(response.status_code, 400)
