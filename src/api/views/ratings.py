from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import views as drf_views
from rest_framework.response import Response

from api.examples import RATINGS_EXAMPLE
from api.helpers import check_supported_source
from api.schemas import (
    BadRequestResponse,
    MediaIdParam,
    MediaTypeParam,
    NotFoundResponse,
    SourceCompleteParam,
)
from api.serializers import RatingsResponseSerializer
from app.models import MediaTypes, Sources
from app.providers import mdblist

RATING_SOURCES = {
    MediaTypes.MOVIE.value: [Sources.TMDB.value],
    MediaTypes.TV.value: [Sources.TMDB.value],
    MediaTypes.ANIME.value: [Sources.MAL.value],
}


# /api/v1/media/[media_type]/[source]/[media_id]/ratings/
class MediaRatingsView(drf_views.APIView):
    """Media ratings view."""

    serializer_class = RatingsResponseSerializer

    @extend_schema(
        operation_id="media_ratings_get",
        summary="Get media ratings",
        description=(
            "Ratings of the media on other sites, such as the Rotten Tomatoes "
            "critics and audience scores, Metacritic, IMDb, Letterboxd and Trakt, "
            "from MDBList. The server needs the `MDBLIST_API` setting, otherwise "
            "`enabled` is false and `ratings` empty. Show `attribution`, linked to "
            "`attribution_url`, wherever the ratings appear."
        ),
        parameters=[MediaTypeParam, SourceCompleteParam, MediaIdParam],
        responses={
            200: OpenApiResponse(
                RatingsResponseSerializer,
                description="Successful response",
                examples=[RATINGS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def get(self, _request, media_type, source, media_id):
        """Retrieve the ratings of a movie, tv serie or anime on other sites."""
        check_supported_source(RATING_SOURCES, media_type, source, "ratings")

        enabled = mdblist.is_enabled()
        ratings = mdblist.media_ratings(media_type, source, media_id) if enabled else []
        data = {
            "enabled": enabled,
            "ratings": ratings,
            "attribution": mdblist.ATTRIBUTION,
            "attribution_url": mdblist.ATTRIBUTION_URL,
        }
        return Response(RatingsResponseSerializer(data).data, status=HTTP.OK)
