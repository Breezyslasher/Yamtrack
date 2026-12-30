from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import override_settings

from app.models import MediaTypes, Sources
from app.providers import mdblist

from .base import YamtrackApiTestCase

MDBLIST_MOVIE = {
    "title": "The Matrix",
    "ratings": [
        {"source": "imdb", "value": 8.7, "score": 87, "votes": 2100000},
        {
            "source": "tomatoes",
            "value": 83,
            "score": 83,
            "votes": 205,
            "url": "https://www.rottentomatoes.com/m/matrix",
        },
        {"source": "popcorn", "value": 85, "score": 85, "votes": 33000000},
        {"source": "metacritic", "value": 73, "score": 73, "votes": 35},
        # Sources without data for the media come with empty values
        {"source": "letterboxd", "value": None, "score": None, "votes": None},
        {"source": "newsite", "value": 4, "score": 80, "votes": 10},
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
            [(r["source"], r["name"], r["score"]) for r in payload["ratings"]],
            [
                ("imdb", "IMDb", 87),
                ("tomatoes", "Rotten Tomatoes", 83),
                ("popcorn", "Rotten Tomatoes Audience", 85),
                ("metacritic", "Metacritic", 73),
                ("newsite", "newsite", 80),
            ],
        )
        self.assertEqual(
            payload["ratings"][1]["url"],
            "https://www.rottentomatoes.com/m/matrix",
        )
        self.assertIsNone(payload["ratings"][0]["url"])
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
        self.assertEqual(len(response.json()["ratings"]), 5)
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
