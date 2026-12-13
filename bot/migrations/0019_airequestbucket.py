from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("bot", "0018_codefeedback_skill_gaps"),
    ]

    operations = [
        migrations.CreateModel(
            name="AIRequestBucket",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("telegram_id", models.BigIntegerField()),
                ("window_start", models.DateTimeField()),
                ("request_count", models.PositiveIntegerField(default=0)),
            ],
            options={
                "indexes": [
                    models.Index(fields=["window_start"], name="bot_ai_bucket_window"),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="airequestbucket",
            constraint=models.UniqueConstraint(
                fields=("telegram_id", "window_start"),
                name="unique_ai_request_user_window",
            ),
        ),
    ]
