import unittest
from types import SimpleNamespace

from bot.ui.keyboards import (
    challenge_keyboard,
    ANALYTICS_BUTTON,
    experience_keyboard,
    goal_clarification_keyboard,
    goal_retry_keyboard,
    main_menu_keyboard,
    onboarding_keyboard,
    retry_keyboard,
    roadmap_node_keyboard,
    roadmap_overview_keyboard,
    roadmap_setup_keyboard,
)
from bot.ui.messages import (
    MAX_MESSAGE_LENGTH,
    escape_html,
    format_challenge,
    format_language_confirmation,
    format_onboarding_prompt,
    format_profile,
    format_attempts,
    format_submission_feedback,
    format_roadmap_node,
    format_roadmap_overview,
    format_roadmap_setup,
)
from bot.roadmap_templates import get_template


class UIComponentTests(unittest.TestCase):
    def test_main_menu_has_consistent_primary_navigation(self):
        markup = main_menu_keyboard()
        labels = [button.text for row in markup.keyboard for button in row]

        self.assertEqual(len(labels), 15)
        self.assertIn("🔥 چالش روز", labels)
        self.assertIn("📨 ارسال راه‌حل", labels)
        self.assertIn("❔ راهنما", labels)
        self.assertIn(ANALYTICS_BUTTON, labels)
        self.assertIn("🧭 مسیر یادگیری", labels)
        self.assertIn("📊 مهارت‌ها و نقاط ضعف", labels)
        self.assertIn("🧪 بررسی کد", labels)
        self.assertIn("🎯 سنجش مهارت", labels)
        self.assertIn("🔁 مرور مهارت‌ها", labels)
        self.assertIn("🧱 پروژه‌های عملی", labels)

    def test_roadmap_setup_and_node_keyboards_expose_safe_actions(self):
        template = get_template("django_backend")
        setup = roadmap_setup_keyboard(template, {"python_fundamentals"})
        setup_callbacks = [button.callback_data for row in setup.inline_keyboard for button in row]
        self.assertIn("roadmap:skill:python_fundamentals", setup_callbacks)
        self.assertIn("roadmap:generate", setup_callbacks)

        node = SimpleNamespace(pk=5, status="available")
        details = roadmap_node_keyboard(12, node)
        detail_callbacks = [button.callback_data for row in details.inline_keyboard for button in row]
        self.assertEqual(detail_callbacks, ["roadmap:start:12:5", "roadmap:overview:12"])

    def test_roadmap_messages_escape_dynamic_content_and_remain_compact(self):
        template = get_template("python_general")
        setup = format_roadmap_setup(template, {"python_fundamentals"})
        self.assertIn("Python fundamentals", setup)
        roadmap = SimpleNamespace(target_role="<Backend>")
        node = SimpleNamespace(
            pk=4,
            title="<Django>",
            description="<unsafe & text>",
            objectives=["Build an API"],
            prerequisites=SimpleNamespace(all=lambda: []),
            difficulty="medium",
            status="available",
        )
        overview = format_roadmap_overview(roadmap, [node])
        detail = format_roadmap_node(node)
        self.assertIn("&lt;Backend&gt;", overview)
        self.assertIn("&lt;Django&gt;", detail)
        self.assertIn("&lt;unsafe &amp; text&gt;", detail)
        self.assertLess(len(overview), MAX_MESSAGE_LENGTH)
        self.assertLess(len(detail), MAX_MESSAGE_LENGTH)

    def test_challenge_message_includes_escaped_roadmap_stage_when_linked(self):
        challenge = format_challenge(
            {
                "title": "API work",
                "description": "Build an endpoint.",
                "difficulty": "medium",
                "roadmap_node": {"title": "<Django APIs>"},
            },
            SimpleNamespace(experience_level="mid", primary_language="Python"),
        )
        self.assertIn("مرحلهٔ مسیر: &lt;Django APIs&gt;", challenge)

    def test_roadmap_overview_keyboard_paginates_node_details(self):
        nodes = [SimpleNamespace(pk=index, title=f"Skill {index}", status="locked") for index in range(7)]
        markup = roadmap_overview_keyboard(9, nodes, offset=5)
        callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
        self.assertIn("roadmap:node:9:5", callbacks)
        self.assertIn("roadmap:node:9:6", callbacks)
        self.assertIn("roadmap:page:9:0", callbacks)

    def test_onboarding_keyboard_offers_back_and_cancel_for_later_steps(self):
        markup = onboarding_keyboard("goal")
        labels = [button.text for row in markup.keyboard for button in row]

        self.assertIn("بازگشت", labels)
        self.assertIn("لغو عملیات", labels)

    def test_onboarding_keyboards_offer_language_goal_and_experience_choices(self):
        languages = {button.text for row in onboarding_keyboard("language").keyboard for button in row}
        goals = {button.text for row in onboarding_keyboard("goal").keyboard for button in row}
        experience_markup = experience_keyboard()
        experience = {
            button.callback_data
            for row in experience_markup.inline_keyboard
            for button in row
        }
        experience_labels = {
            button.text
            for row in experience_markup.inline_keyboard
            for button in row
        }
        clarifications = {button.text for row in goal_clarification_keyboard().keyboard for button in row}
        retries = {button.callback_data for row in goal_retry_keyboard().inline_keyboard for button in row}

        self.assertIn("Python", languages)
        self.assertIn("➕ زبان دیگر", languages)
        self.assertIn("استخدام بک‌اند", goals)
        self.assertIn("هدف شخصی", goals)
        self.assertTrue({"تازه‌کار", "متوسط", "پیشرفته"}.issubset(experience_labels))
        self.assertFalse({"Junior", "Mid", "Senior"}.intersection(experience_labels))
        self.assertEqual(
            {"onboarding:experience:junior", "onboarding:experience:mid", "onboarding:experience:senior", "onboarding:back", "onboarding:cancel"},
            experience,
        )
        self.assertTrue({"فریلنسری", "استخدام", "ساخت محصول", "تقویت مهارت‌ها"}.issubset(clarifications))
        self.assertIn("onboarding:goal:retry", retries)

    def test_onboarding_and_profile_messages_use_html_and_escape_dynamic_values(self):
        profile = format_profile(
            SimpleNamespace(primary_language="<Python>", experience_level="mid", goal="<build & ship>", username="<@learner>", adaptive_difficulty="hard")
        )
        prompts = [format_onboarding_prompt(step) for step in ("language", "experience", "goal")]

        self.assertIn("<b>👤 پروفایل من</b>", profile)
        self.assertIn("&lt;Python&gt;", profile)
        self.assertIn("&lt;@learner&gt;", profile)
        self.assertIn("سطح تجربه: متوسط", profile)
        self.assertIn("سطح چالش‌ها: دشوار", profile)
        self.assertNotIn("mid", profile)
        self.assertNotIn("<@learner>", profile)
        self.assertTrue(all("<b>تنظیم پروفایل</b>" in prompt for prompt in prompts))
        self.assertTrue(all("**" not in prompt for prompt in prompts))
        self.assertNotIn("**", profile)

        confirmation = format_language_confirmation("<Ballerina>")
        self.assertIn("&lt;Ballerina&gt;", confirmation)
        self.assertNotIn("<Ballerina>", confirmation)

    def test_progress_and_submission_messages_use_clear_persian_labels_and_digits(self):
        attempts = format_attempts(
            [{"date": "2026-12-25", "challenge_key": "daily_python"}],
            3,
        )
        self.assertIn("روزهای پیاپی تمرین: ۳", attempts)
        self.assertNotIn("استریک", attempts)

        feedback = SimpleNamespace(
            score=0.85,
            strengths="ساختار کد روشن است.",
            weaknesses="مدیریت خطا را کامل‌تر کن.",
            suggestions="برای ورودی نامعتبر تست بنویس.",
        )
        rendered = format_submission_feedback(
            feedback,
            streak=4,
            used_local=False,
            verification_score=0.9,
            verification_reason="The solution covers the main requirements.",
        )
        self.assertIn("امتیاز راه‌حل: ۸.۵/۱۰", rendered)
        self.assertIn("روزهای پیاپی تمرین: ۴", rendered)
        self.assertIn("۹۰٪", rendered)
        self.assertNotIn("استریک", rendered)
        self.assertNotIn("نمره شما", rendered)

    def test_contextual_keyboard_callbacks_have_matching_namespaces(self):
        callbacks = {
            button.callback_data
            for row in challenge_keyboard().inline_keyboard
            for button in row
        }
        retry_callbacks = {
            button.callback_data
            for row in retry_keyboard("challenge:retry").inline_keyboard
            for button in row
        }

        self.assertIn("challenge:hint:1", callbacks)
        self.assertIn("nav:submit", callbacks)
        self.assertIn("challenge:retry", retry_callbacks)

    def test_dynamic_message_values_are_escaped_and_bounded(self):
        challenge = format_challenge(
            {"title": "<script>", "description": "<&" * MAX_MESSAGE_LENGTH, "hint": "look"},
            SimpleNamespace(experience_level="junior", primary_language="Python"),
        )
        profile = format_profile(
            SimpleNamespace(primary_language="<Python>", experience_level="mid", goal="x" * 5000, username=None, adaptive_difficulty="easy")
        )

        self.assertIn("&lt;script&gt;", challenge)
        self.assertNotIn("<script>", challenge)
        self.assertLess(len(challenge), MAX_MESSAGE_LENGTH)
        self.assertIn("&lt;Python&gt;", profile)
        self.assertLess(len(profile), MAX_MESSAGE_LENGTH)

    def test_escape_html_does_not_cut_an_entity(self):
        self.assertEqual(escape_html("&&", limit=5), "&amp;")


    def test_phase_one_formatters_escape_untrusted_ai_fields(self):
        from bot.ui.messages import format_standalone_code_review, format_skill_assessment_question, format_skill_assessment_result
        review = format_standalone_code_review({
            "score": 0.8, "source": "ai", "summary": "<script>alert(1)</script>",
            "strengths": ["<b>unsafe</b>"], "findings": [{
                "severity": "high", "category": "security", "line": 2,
                "evidence": "<img src=x>", "recommendation": "<script>fix</script>",
            }],
            "complexity": {"time": "O(n)", "space": "O(1)"}, "next_steps": ["<unsafe>"],
        })
        question = format_skill_assessment_question({
            "prompt": "<question>", "skill_name": "<skill>", "index": 0, "total": 6,
        })
        result = format_skill_assessment_result({
            "correct": 1, "total": 6,
            "skills": [{"name": "<Python>", "correct": False, "recommendation": "<practice>"}],
        })
        malformed_category = format_standalone_code_review({
            "score": 0.5,
            "source": "ai",
            "summary": "Review completed.",
            "findings": [{"severity": "low", "category": ["malformed"], "evidence": "detail"}],
        })
        self.assertIn("malformed", malformed_category)
        for value in (review, question, result, malformed_category):
            self.assertNotIn("<script>", value)
            self.assertNotIn("<img", value)
            self.assertLess(len(value), MAX_MESSAGE_LENGTH)
        self.assertIn("&lt;question&gt;", question)
        self.assertIn("&lt;Python&gt;", result)

    def test_long_standalone_review_is_trimmed_without_cutting_html(self):
        from bot.ui.messages import format_standalone_code_review
        report = {
            "score": 0.4, "source": "local", "truncated": True,
            "summary": "<summary>" * 200,
            "strengths": ["<strong>" * 100 for _ in range(8)],
            "findings": [{
                "severity": "high", "category": "security", "line": index + 1,
                "evidence": "<evidence>" * 100,
                "recommendation": "<recommendation>" * 100,
            } for index in range(8)],
            "complexity": {"time": "O(n)" * 100, "space": "O(1)" * 100},
            "next_steps": ["<next>" * 100 for _ in range(3)],
        }
        rendered = format_standalone_code_review(report)
        self.assertLessEqual(len(rendered), MAX_MESSAGE_LENGTH - 100)
        self.assertTrue(rendered.startswith("<b>"))
        self.assertIn("</b>", rendered)

    def test_assessment_keyboard_contains_only_answer_keys_and_session_scoped_callbacks(self):
        from bot.ui.keyboards import skill_assessment_keyboard
        keyboard = skill_assessment_keyboard("0123456789abcdef0123456789abcdef", {
            "index": 2,
            "options": {"a": "Option A", "b": "Option B"},
        })
        callbacks = [button.callback_data for row in keyboard.inline_keyboard for button in row]
        self.assertEqual(
            callbacks,
            [
                "assess:0123456789abcdef0123456789abcdef:2:a",
                "assess:0123456789abcdef0123456789abcdef:2:b",
                "assess:cancel:0123456789abcdef0123456789abcdef",
            ],
        )


    def test_assessment_result_remains_complete_html_when_input_is_oversized(self):
        from bot.ui.messages import format_skill_assessment_result
        result = format_skill_assessment_result({
            "correct": 6,
            "total": 6,
            "skills": [{
                "name": "<name>" * 200,
                "correct": False,
                "recommendation": "<recommendation>" * 200,
                "explanation": "<explanation>" * 200,
            } for _ in range(10)],
        })
        self.assertLessEqual(len(result), MAX_MESSAGE_LENGTH - 100)
        self.assertTrue(result.endswith("</i>"))
        self.assertEqual(result.count("<b>"), result.count("</b>"))
        self.assertEqual(result.count("<i>"), result.count("</i>"))


    def test_smart_assessment_messages_include_question_difficulty_and_per_skill_score(self):
        from bot.ui.messages import format_skill_assessment_question, format_skill_assessment_result

        question = format_skill_assessment_question({
            "prompt": "Choose the best structure.",
            "skill_name": "data structures",
            "index": 4,
            "total": 12,
            "difficulty": "hard",
        })
        result = format_skill_assessment_result({
            "correct": 9,
            "total": 12,
            "adaptive": True,
            "skills": [{
                "name": "<Python>",
                "correct": False,
                "correct_count": 1,
                "total": 2,
                "level": "developing",
                "highest_difficulty_label": "پیشرفته",
                "recommendation": "<practice>",
                "explanation": "<evidence>",
            }],
        })
        self.assertIn("پرسش ۵ از ۱۲", question)
        self.assertIn("سطح سؤال: پیشرفته", question)
        self.assertIn("&lt;Python&gt;", result)
        self.assertIn("در حال یادگیری", result)
        self.assertIn("۱/۲", result)
        self.assertNotIn("<practice>", result)
        self.assertNotIn("<evidence>", result)
        self.assertLess(len(result), MAX_MESSAGE_LENGTH)

    def test_spaced_review_keyboard_uses_session_scoped_callbacks(self):
        from bot.ui.keyboards import skill_review_keyboard
        keyboard = skill_review_keyboard("0123456789abcdef0123456789abcdef", {
            "index": 1,
            "options": {"a": "Option A", "b": "Option B"},
        })
        callbacks = [button.callback_data for row in keyboard.inline_keyboard for button in row]
        self.assertEqual(callbacks, [
            "skillreview:0123456789abcdef0123456789abcdef:1:a",
            "skillreview:0123456789abcdef0123456789abcdef:1:b",
            "skillreview:cancel:0123456789abcdef0123456789abcdef",
        ])
        self.assertTrue(all(len(value.encode("utf-8")) <= 64 for value in callbacks))

    def test_spaced_review_messages_escape_dynamic_values_and_show_interval(self):
        from bot.ui.messages import format_skill_review_question, format_skill_review_result
        question = format_skill_review_question({
            "prompt": "<prompt>", "skill_name": "<skill>", "index": 0, "total": 2, "difficulty": "hard",
        })
        result = format_skill_review_result({
            "correct": 1, "total": 1,
            "reviews": [{"skill_key": "unknown<skill>", "correct": False, "interval_days": 1}],
        })
        self.assertIn("مرور فاصله‌دار ۱ از ۲", question)
        self.assertIn("&lt;prompt&gt;", question)
        self.assertIn("سطح سؤال: پیشرفته", question)
        self.assertNotIn("<skill>", result)
        self.assertIn("۱ روز دیگر", result)
        wrong_result = format_skill_review_result({
            "correct": 0, "total": 1,
            "reviews": [{
                "skill_key": "testing", "correct": False, "correct_option": "<expected>",
                "explanation": "<reason>", "interval_days": 1,
            }],
        })
        self.assertIn("پاسخ درست: &lt;expected&gt;", wrong_result)
        self.assertIn("توضیح: &lt;reason&gt;", wrong_result)
        self.assertNotIn("<expected>", wrong_result)
        self.assertLess(len(result), MAX_MESSAGE_LENGTH)


if __name__ == "__main__":
    unittest.main()
