from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from app.models import MediaTypes, Sources
from app.providers import services

MOVIE_METADATA = {
    "media_id": "603",
    "title": "The Matrix",
    "media_type": MediaTypes.MOVIE.value,
    "source": Sources.TMDB.value,
    "image": "https://image.tmdb.org/t/p/w500/matrix.jpg",
    "max_progress": 1,
    "related": {"recommendations": []},
}

RATINGS = [
    {
        "source": "imdb",
        "name": "IMDb",
        "value": 8.7,
        "score": 87,
        "votes": 2303847,
        "url": "https://www.imdb.com/title/tt0133093/",
    },
    {
        "source": "tomatoes",
        "name": "Rotten Tomatoes",
        "value": 83,
        "score": 83,
        "votes": 209,
        "url": "https://www.rottentomatoes.com/m/matrix",
    },
    {
        "source": "popcorn",
        "name": "Rotten Tomatoes Audience",
        "value": 85,
        "score": 85,
        "votes": 250000,
        "url": "https://www.rottentomatoes.com/m/matrix",
    },
    {
        "source": "letterboxd",
        "name": "Letterboxd",
        "value": 4.2,
        "score": 84,
        "votes": 3309406,
        "url": "https://letterboxd.com/film/the-matrix/",
    },
    {
        "source": "rogerebert",
        "name": "Roger Ebert",
        "value": 3.0,
        "score": None,
        "votes": None,
        "url": None,
    },
]


@patch("app.views.services.get_media_metadata", return_value=MOVIE_METADATA)
class ExternalRatingsTests(TestCase):
    """Test the ratings from other sites on the media details page."""

    def setUp(self):
        """Create and log in a user."""
        cache.clear()
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)
        self.details_url = reverse(
            "media_details",
            kwargs={
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.MOVIE.value,
                "media_id": "603",
                "title": "the-matrix",
            },
        )

    @override_settings(MDBLIST_API="key")
    @patch("app.views.mdblist.media_ratings", return_value=RATINGS)
    def test_shows_the_picked_ratings(self, _mock_ratings, _mock_metadata):
        """Only the picked sources are shown, as they read on their sites."""
        self.user.rating_sources = ["tomatoes", "popcorn", "rogerebert"]
        self.user.save()

        response = self.client.get(self.details_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [
                (rating["source"], rating["display"])
                for rating in response.context["external_ratings"]
            ],
            [("tomatoes", "83%"), ("popcorn", "85%"), ("rogerebert", "3/4")],
        )
        self.assertContains(response, "Rotten Tomatoes Audience")
        self.assertContains(response, "https://www.rottentomatoes.com/m/matrix")
        self.assertNotContains(response, "Letterboxd")
        self.assertContains(response, "https://mdblist.com")

    @override_settings(MDBLIST_API="key")
    @patch("app.views.mdblist.media_ratings", return_value=RATINGS)
    def test_values_on_their_scale(self, _mock_ratings, _mock_metadata):
        """IMDb reads out of 10 and Letterboxd out of 5."""
        self.user.rating_sources = ["imdb", "letterboxd"]
        self.user.save()

        response = self.client.get(self.details_url)

        self.assertEqual(
            [rating["display"] for rating in response.context["external_ratings"]],
            ["8.7/10", "4.2/5"],
        )

    @override_settings(MDBLIST_API="")
    @patch("app.views.mdblist.media_ratings")
    def test_hidden_without_mdblist_key(self, mock_ratings, _mock_metadata):
        """Without an MDBList key there are no ratings and no MDBList call."""
        response = self.client.get(self.details_url)

        self.assertEqual(response.context["external_ratings"], [])
        self.assertNotContains(response, "https://mdblist.com")
        mock_ratings.assert_not_called()

    @override_settings(MDBLIST_API="key")
    @patch("app.views.mdblist.media_ratings")
    def test_no_sources_picked(self, mock_ratings, _mock_metadata):
        """A user who turned every source off doesn't call MDBList."""
        self.user.rating_sources = []
        self.user.save()

        response = self.client.get(self.details_url)

        self.assertEqual(response.context["external_ratings"], [])
        mock_ratings.assert_not_called()

    @override_settings(MDBLIST_API="key")
    @patch(
        "app.views.mdblist.media_ratings",
        side_effect=services.ProviderAPIError("mdblist", Exception("down")),
    )
    def test_mdblist_error_keeps_the_page(self, _mock_ratings, _mock_metadata):
        """A failing MDBList request leaves out the ratings, not the page."""
        response = self.client.get(self.details_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["external_ratings"], [])
