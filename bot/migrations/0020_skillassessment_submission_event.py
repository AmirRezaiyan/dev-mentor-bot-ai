from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("bot", "0019_airequestbucket"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="skillassessment",
            name="unique_skill_assessment_per_challenge",
        ),
        migrations.AddField(
            model_name="skillassessment",
            name="submission_event",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="skill_assessments",
                to="bot.processedsubmissionevent",
            ),
        ),
        migrations.AddConstraint(
            model_name="skillassessment",
            constraint=models.UniqueConstraint(
                condition=models.Q(("submission_event__isnull", True)),
                fields=("user", "challenge", "skill"),
                name="unique_legacy_skill_assessment",
            ),
        ),
        migrations.AddConstraint(
            model_name="skillassessment",
            constraint=models.UniqueConstraint(
                condition=models.Q(("submission_event__isnull", False)),
                fields=("submission_event", "skill"),
                name="unique_event_skill_assessment",
            ),
        ),
    ]
