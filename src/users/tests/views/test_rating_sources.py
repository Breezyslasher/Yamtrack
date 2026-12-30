from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


class RatingSourcesPreferenceTests(TestCase):
    """Tests for the rating sources preference."""

    def setUp(self):
        """Create and log in a user."""
        patcher = patch(
            "users.views.tmdb.watch_provider_regions",
            return_value=[("UNSET", "Disabled"), ("US", "United States")],
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.credentials = {"username": "testuser", "password": "testpass123"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

    def test_default_sources(self):
        """New users see the Rotten Tomatoes, IMDb and Metacritic ratings."""
        self.assertEqual(
            self.user.rating_sources,
            ["tomatoes", "popcorn", "imdb", "metacritic"],
        )

    @override_settings(MDBLIST_API="key")
    def test_setting_shown_with_mdblist_key(self):
        """The rating sources are shown when the server has an MDBList key."""
        response = self.client.get(reverse("preferences"))

        self.assertContains(response, 'name="rating_sources"')
        self.assertContains(response, 'value="letterboxd"')

    @override_settings(MDBLIST_API="")
    def test_setting_hidden_without_mdblist_key(self):
        """The rating sources are hidden when there are no ratings to show."""
        response = self.client.get(reverse("preferences"))

        self.assertNotContains(response, 'name="rating_sources"')

    @override_settings(MDBLIST_API="key")
    def test_post_saves_sources(self):
        """The picked sources are saved, in display order, without unknown ones."""
        self.client.post(
            reverse("preferences"),
            {"rating_sources": ["letterboxd", "tomatoes", "unknown"]},
        )

        self.user.refresh_from_db()
        self.assertEqual(self.user.rating_sources, ["letterboxd", "tomatoes"])

    @override_settings(MDBLIST_API="key")
    def test_post_without_sources_hides_all(self):
        """Turning every source off saves an empty list."""
        self.client.post(reverse("preferences"), {})

        self.user.refresh_from_db()
        self.assertEqual(self.user.rating_sources, [])

    @override_settings(MDBLIST_API="")
    def test_post_without_key_keeps_sources(self):
        """Saving the preferences without the section keeps the sources."""
        self.client.post(reverse("preferences"), {})

        self.user.refresh_from_db()
        self.assertEqual(
            self.user.rating_sources,
            ["tomatoes", "popcorn", "imdb", "metacritic"],
        )
