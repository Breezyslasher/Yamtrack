from django.db import migrations, models

import users.models


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0062_merge_include_specials_watch_price_quality"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="rating_sources",
            field=models.JSONField(
                blank=True,
                default=users.models.default_rating_sources,
                help_text="MDBList rating sources to show on the media details",
            ),
        ),
    ]
