from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("bot", "0017_skillassessment_userskillprogress"),
    ]

    operations = [
        migrations.AddField(
            model_name="codefeedback",
            name="skill_gaps",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
