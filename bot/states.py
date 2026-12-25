from aiogram.fsm.state import StatesGroup, State

class Onboarding(StatesGroup):
    language = State()        # زبان برنامه‌نویسی
    language_custom = State() # نام زبان دلخواه
    language_confirm = State() # تأیید زبان ناشناخته
    experience = State()      # سطح تجربه
    goal = State()            # هدف از یادگیری/پروژه


class RoadmapSetup(StatesGroup):
    confirming_known_skills = State()

class ChallengeSubmission(StatesGroup):
    awaiting_submission = State()

class DebugSubmission(StatesGroup):
    awaiting_error: State = State()


class CodeReviewSubmission(StatesGroup):
    awaiting_code: State = State()


class GitHubExplanation(StatesGroup):
    awaiting_url = State()


class ProjectEvidenceSubmission(StatesGroup):
    awaiting_evidence = State()
