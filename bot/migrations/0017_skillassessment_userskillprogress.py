# Generated for progress-based skill feedback.
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("bot", "0016_learningskill_revision_roadmapnode_skill_revision"),
    ]

    operations = [
        migrations.CreateModel(
            name="SkillAssessment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("severity", models.CharField(choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")], max_length=8)),
                ("confidence", models.FloatField()),
                ("evidence", models.CharField(blank=True, max_length=500)),
                ("source", models.CharField(choices=[("ai", "AI review"), ("local", "Local review")], default="ai", max_length=8)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("challenge", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="skill_assessments", to="bot.dailychallenge")),
                ("skill", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="assessments", to="bot.learningskill")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="skill_assessments", to="bot.botuser")),
            ],
            options={
                "indexes": [
                    models.Index(fields=["user", "skill", "-created_at"], name="bot_skillas_user_id_skill_i"),
                    models.Index(fields=["user", "-created_at"], name="bot_skillas_user_id_6c55d3_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="UserSkillProgress",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("mastery_score", models.FloatField(default=0.5)),
                ("weakness_score", models.FloatField(default=0.0)),
                ("assessment_count", models.PositiveIntegerField(default=0)),
                ("trend", models.CharField(choices=[("improving", "Improving"), ("stable", "Stable"), ("declining", "Declining")], default="stable", max_length=10)),
                ("last_assessed_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("skill", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="user_progress", to="bot.learningskill")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="skill_progress", to="bot.botuser")),
            ],
            options={
                "indexes": [models.Index(fields=["user", "weakness_score"], name="bot_userski_user_id_weakne_idx")],
            },
        ),
        migrations.AddConstraint(
            model_name="skillassessment",
            constraint=models.UniqueConstraint(fields=("user", "challenge", "skill"), name="unique_skill_assessment_per_challenge"),
        ),
        migrations.AddConstraint(
            model_name="skillassessment",
            constraint=models.CheckConstraint(condition=models.Q(("confidence__gte", 0.0), ("confidence__lte", 1.0)), name="skillassessment_confidence_range"),
        ),
        migrations.AddConstraint(
            model_name="userskillprogress",
            constraint=models.UniqueConstraint(fields=("user", "skill"), name="unique_user_skill_progress"),
        ),
        migrations.AddConstraint(
            model_name="userskillprogress",
            constraint=models.CheckConstraint(condition=models.Q(("mastery_score__gte", 0.0), ("mastery_score__lte", 1.0)), name="userskillprogress_mastery_range"),
        ),
        migrations.AddConstraint(
            model_name="userskillprogress",
            constraint=models.CheckConstraint(condition=models.Q(("weakness_score__gte", 0.0), ("weakness_score__lte", 1.0)), name="userskillprogress_weakness_range"),
        ),
    ]
