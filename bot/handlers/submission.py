import tempfile
import os
import logging
import math
from aiogram.filters import Command, StateFilter
from aiogram import Router, F
from aiogram.types import Message
from aiogram.fsm.context import FSMContext
from asgiref.sync import sync_to_async
from django.utils import timezone
from bot.services.code_review_service import review_code_structured
from bot.states import ChallengeSubmission
from bot.models import BotUser, DailyChallenge, ChallengeAttempt
from bot.utils.security import ALLOWED_SUBMISSION_EXTENSIONS, is_payload_too_large
from bot.services.challenge_service import (
    acquire_submission_claim,
    finalize_submission,
    has_processed_submission_event,
    record_failed_submission,
    release_submission_claim,
    verify_submission,
)
from bot.ui.keyboards import CANCEL_BUTTON, main_menu_keyboard, submission_keyboard
from bot.ui.messages import escape_html, format_submission_feedback
from bot.utils.submission_state import (
    clear_active_submission_state,
    clear_submission_state_if_current,
)

router = Router()
logger = logging.getLogger(__name__)

async def _read_document_text(message: Message) -> str | None:
    if not message.document:
        return None
    # Telegram's file_size is optional. Reject unknown or malformed metadata before
    # downloading so an unbounded file cannot be fetched and only then rejected.
    reported_size = getattr(message.document, "file_size", None)
    if (
        isinstance(reported_size, bool)
        or not isinstance(reported_size, int)
        or reported_size <= 0
        or is_payload_too_large(reported_size, None)
    ):
        logger.warning("Rejected document with missing, invalid, empty, or oversized file_size")
        return None
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            # Never use the user-supplied filename as a filesystem path.
            path = os.path.join(tmpdir, "submission.txt")
            await message.bot.download(message.document, destination=path)
            if is_payload_too_large(None, os.path.getsize(path)):
                return None
            with open(path, "rb") as f:
                raw = f.read(200_001)
            if len(raw) > 200_000:
                return None
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    return raw.decode("latin-1")
                except Exception:
                    return None
    except Exception as exc:
        logger.exception("Failed to download/read document: %s", exc)
        return None

async def _cancel_submission(message: Message, state: FSMContext) -> bool:
    telegram_user_id = getattr(getattr(message, "from_user", None), "id", None)
    cleared = await clear_active_submission_state(state, telegram_user_id)
    return cleared is not False


@router.message(StateFilter(ChallengeSubmission.awaiting_submission), Command("cancel"))
@router.message(StateFilter(ChallengeSubmission.awaiting_submission), F.text == CANCEL_BUTTON)
async def cancel_submission(message: Message, state: FSMContext):
    if not await _cancel_submission(message, state):
        await message.answer("لغو انجام نشد؛ رزرو ارسال هنوز آزاد نشده است. کمی بعد دوباره تلاش کن.")
        return
    await message.answer("ارسال راه‌حل لغو شد.", reply_markup=main_menu_keyboard())


@router.message(StateFilter(ChallengeSubmission.awaiting_submission), Command("menu", "help"))
async def leave_submission_for_menu(message: Message, state: FSMContext):
    if not await _cancel_submission(message, state):
        await message.answer("هنوز نتوانستم رزرو ارسال را آزاد کنم؛ برای جلوگیری از ثبت ناقص، وضعیت فعلی حفظ شد. کمی بعد دوباره تلاش کن.")
        return
    await message.answer("ارسال راه‌حل لغو شد. اگر بعداً خواستی ادامه بدهی، /challenge_done را بزن.", reply_markup=main_menu_keyboard())


@router.message(StateFilter(ChallengeSubmission.awaiting_submission), (F.text & ~F.text.startswith("/")) | F.document)
async def handle_submission(message: Message, state: FSMContext):
    data = await state.get_data()
    challenge_key = data.get("challenge_key")
    submission_session_id = data.get("submission_session_id")
    progress_message = None

    async def update_progress(text: str, *, parse_mode: str | None = None):
        if progress_message:
            try:
                kwargs = {"parse_mode": parse_mode} if parse_mode else {}
                await progress_message.edit_text(text, **kwargs)
                return
            except Exception:
                logger.exception("Could not update submission progress message")
        kwargs = {"parse_mode": parse_mode} if parse_mode else {}
        await message.answer(text, **kwargs)

    async def answer_and_clear(text: str):
        try:
            await update_progress(text)
        finally:
            await clear_submission_state_if_current(state, submission_session_id)

    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await answer_and_clear("⚠️ شناسه کاربر در دسترس نیست. لطفاً دوباره تلاش کن.")
        return

    if message.document:
        filename = getattr(message.document, "file_name", None) or ""
        extension = os.path.splitext(filename)[1].lower()
        if extension not in ALLOWED_SUBMISSION_EXTENSIONS:
            await answer_and_clear("نوع فایل پشتیبانی نمی‌شود. فایل متنی یا کد با پسوند مجاز بفرست، یا /challenge_done را دوباره اجرا کن.")
            return

    try:
        user = await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user_id).first())()
    except Exception as exc:
        logger.exception("Failed to load submission user: %s", exc)
        await answer_and_clear("❌ خطایی هنگام دریافت اطلاعات کاربر رخ داد.")
        return
    if not user:
        await answer_and_clear("⚠️ کاربری پیدا نشد. ابتدا /start بزن.")
        return

    chat_id = getattr(getattr(message, "chat", None), "id", None)
    message_id = getattr(message, "message_id", None)
    if not isinstance(chat_id, int) or isinstance(chat_id, bool) or not isinstance(message_id, int) or isinstance(message_id, bool):
        await answer_and_clear("شناسهٔ پیام در دسترس نیست. لطفاً ارسال راه‌حل را دوباره شروع کن.")
        return

    submission_text = None
    if message.text:
        submission_text = message.text.strip()
    elif message.document:
        size = getattr(message.document, "file_size", None)
        if is_payload_too_large(size, None):
            await answer_and_clear("❌ فایل خیلی بزرگ است. لطفاً فایل‌های متنی کوچکتر از 200KB ارسال کنید.")
            return
        submission_text = await _read_document_text(message)
        if not submission_text:
            await answer_and_clear("فایل قابل خواندن نبود — لطفاً کد را به صورت متن (paste) یا فایل متنی ارسال کن.")
            return

    if not submission_text or not submission_text.strip():
        await answer_and_clear("متن کدی پیدا نشد. لطفاً کد را به صورت متن ارسال کن یا یک فایل متنی آپلود کن.")
        return

    today = timezone.localdate()
    try:
        dc = await sync_to_async(lambda: DailyChallenge.objects.filter(user=user, date=today).first())()
    except Exception as exc:
        logger.exception("Failed to load today's challenge: %s", exc)
        await answer_and_clear("❌ خطایی هنگام دریافت چالش امروز رخ داد.")
        return
    if not dc:
        await answer_and_clear("خطا: چالشی برای امروز پیدا نشد. لطفاً ابتدا /daily_challenge را امتحان کن.")
        return

    try:
        already_completed = await sync_to_async(
            lambda: ChallengeAttempt.objects.filter(user=user, date=today).exists()
        )()
    except Exception as exc:
        logger.exception("Failed to check today's submission: %s", exc)
        await answer_and_clear("❌ خطایی هنگام بررسی وضعیت چالش رخ داد.")
        return
    if already_completed:
        await answer_and_clear("✅ تلاش امروز قبلاً ثبت شده است. برای مشاهده تاریخچه از /my_attempts استفاده کنید.")
        return

    try:
        event_already_processed = await sync_to_async(has_processed_submission_event)(chat_id, message_id)
    except Exception as exc:
        logger.exception("Failed to check submission event idempotency: %s", exc)
        await answer_and_clear("❌ خطایی هنگام بررسی پیام رخ داد. لطفاً دوباره تلاش کن.")
        return
    if event_already_processed:
        await update_progress("این پیام قبلاً بررسی شده است؛ برای تلاش تازه، کد را در پیام جدید بفرست.")
        return

    try:
        claim_token = await sync_to_async(acquire_submission_claim)(user, today)
    except Exception as exc:
        logger.exception("Failed to reserve daily submission: %s", exc)
        await answer_and_clear("❌ خطایی هنگام آماده‌سازی ثبت تلاش رخ داد.")
        return
    if claim_token is None:
        # Another handler owns the active submission claim. Preserve the shared
        # FSM state so this duplicate/concurrent update cannot cancel that flow.
        await update_progress("⏳ ارسال امروز در حال بررسی است. لطفاً کمی صبر کنید.")
        return

    async def release_claim():
        try:
            await sync_to_async(release_submission_claim)(user.id, today, claim_token)
        except Exception as exc:
            logger.exception("Failed to release daily submission reservation: %s", exc)

    try:
        await state.update_data(
            claim_token=str(claim_token),
            submission_date=today.isoformat(),
        )
    except Exception:
        logger.exception("Could not persist submission claim metadata in FSM user_id=%s", user_id)
        await release_claim()
        try:
            await clear_submission_state_if_current(state, submission_session_id)
        except Exception:
            logger.exception("Could not clear submission FSM after metadata persistence failed user_id=%s", user_id)
        try:
            await message.answer("ارسال راه‌حل آماده نشد؛ رزرو آزاد شد و هیچ تلاشی ثبت نشد. دوباره /challenge_done را بزن.")
        except Exception:
            logger.exception("Could not report submission setup failure user_id=%s", user_id)
        return

    try:
        progress_message = await message.answer(
            "⏳ راه‌حل دریافت شد؛ در حال بررسی و ثبت نتیجه…\nبرای لغو، «لغو عملیات» را بزن.",
        )
    except Exception as exc:
        logger.exception("Failed to send submission progress message user_id=%s", user_id)
        await release_claim()
        await clear_submission_state_if_current(state, submission_session_id)
        raise

    try:
        verdict = await verify_submission(user, dc, submission_text)
    except Exception as exc:
        logger.exception("verify_submission error: %s", exc)
        await release_claim()
        await answer_and_clear("⚠️ خطایی هنگام بررسی کد رخ داد — بعداً تلاش کن.")
        return

    if (
        not isinstance(verdict, dict)
        or not isinstance(verdict.get("ok"), bool)
        or verdict.get("valid", True) is not True
    ):
        await release_claim()
        await update_progress(
            "⚠️ ارزیابی این ارسال قابل‌اعتماد نبود و هیچ تلاشی ثبت نشد. "
            "لطفاً کمی بعد کد را دوباره بفرست یا /cancel را اجرا کن."
        )
        return

    ok = verdict["ok"]
    try:
        score = float(verdict.get("score", 0.0))
    except (TypeError, ValueError, OverflowError):
        score = math.nan
    reason = verdict.get("reason", "")
    if not math.isfinite(score) or not 0 <= score <= 1:
        await release_claim()
        await answer_and_clear("⚠️ پاسخ بررسی کد معتبر نبود — لطفاً دوباره تلاش کن.")
        return
    if not isinstance(reason, str):
        reason = str(reason)

    if not ok:
        try:
            failure_result = await sync_to_async(record_failed_submission)(
                user.id, today, claim_token, dc.challenge_key, chat_id, message_id
            )
        except Exception as exc:
            logger.exception("Failed to record rejected challenge submission: %s", exc)
            await release_claim()
            failure_result = {}
        if failure_result.get("error") == "already_completed":
            await answer_and_clear("✅ تلاش امروز قبلاً ثبت شده است. برای مشاهده تاریخچه از /my_attempts استفاده کنید.")
            return
        if failure_result.get("error") == "claim_lost":
            await update_progress("⏳ زمان بررسی این ارسال به پایان رسیده است؛ لطفاً دوباره ارسال کنید.")
            return
        if failure_result.get("error") == "duplicate_event":
            await update_progress("این پیام قبلاً بررسی شده است؛ برای تلاش تازه، کد را در پیام جدید بفرست.")
            return

        failure_message = (
            f"کد ارسالی به نظر مرتبط یا کامل نیست.\n"
            f"امتیاز تطبیق: {score:.2f}/1\nدلیل: {reason[:500]}\n\n"
            "کدت را اصلاح و دوباره بفرست، یا /daily_challenge را برای دیدن متن چالش اجرا کن."
        )
        if failure_result.get("recorded"):
            try:
                failed_feedback, failed_local = await review_code_structured(
                    user.id,
                    dc.challenge_key,
                    submission_text,
                    user_level=user.experience_level or "junior",
                    telegram_id=user.telegram_id,
                    submission_event_id=failure_result.get("processed_event_id"),
                )
                if failed_feedback.skill_gaps:
                    gap_names = ", ".join(
                        item["skill"].replace("_", " ")
                        for item in failed_feedback.skill_gaps[:3]
                    )
                    failure_message += (
                        "\n\n<b>نقاطی برای تمرین بیشتر:</b> "
                        + escape_html(gap_names, 250)
                    )
            except Exception:
                logger.exception("Skill-gap review failed after rejected submission user_id=%s", user_id)
        if failure_result.get("difficulty_change") == "decreased":
            failure_message += "\n\nبا هم مبانی را تقویت می‌کنیم؛ چالش‌های بعدی کمی ساده‌تر خواهند بود تا با اطمینان بیشتری پیش بروی."
        await update_progress(failure_message)
        return

    try:
        result = await sync_to_async(finalize_submission)(
            user.id, today, claim_token, dc.challenge_key, chat_id, message_id
        )
    except Exception as exc:
        logger.exception("Failed to record challenge attempt: %s", exc)
        await release_claim()
        await answer_and_clear("❌ خطایی هنگام ثبت تلاش رخ داد.")
        return
    if not isinstance(result, dict):
        await release_claim()
        await answer_and_clear("❌ پاسخ ثبت تلاش معتبر نبود.")
        return
    if result.get("error"):
        await release_claim()
        if result["error"] == "claim_lost":
            await answer_and_clear("⏳ زمان بررسی این ارسال به پایان رسیده است؛ لطفاً دوباره ارسال کنید.")
        elif result["error"] == "already_completed":
            await answer_and_clear("✅ تلاش امروز قبلاً ثبت شده است. برای مشاهده تاریخچه از /my_attempts استفاده کنید.")
        elif result["error"] == "duplicate_event":
            await update_progress("این پیام قبلاً بررسی شده است؛ برای تلاش تازه، کد را در پیام جدید بفرست.")
        else:
            await answer_and_clear("❌ خطایی هنگام ثبت تلاش رخ داد.")
        return

    created = result.get("created")
    if created is False:
        await release_claim()
        await answer_and_clear("✅ تلاش امروز قبلاً ثبت شده است. برای مشاهده تاریخچه از /my_attempts استفاده کنید.")
        return
    if created is not True:
        await release_claim()
        await answer_and_clear("❌ پاسخ ثبت تلاش معتبر نبود.")
        return

    streak = result.get("streak")
    if isinstance(streak, bool) or not isinstance(streak, int) or streak < 1:
        logger.error("Finalizer returned invalid streak value: %r", streak)
        await answer_and_clear("❌ تلاش ثبت شد، اما وضعیت زنجیره قابل محاسبه نبود.")
        return

    if streak <= 1:
        congrats_header = (
            "🎉 تبریک! چالش امروز با موفقیت ثبت شد ✅\n"
            f"سلسله روزهای پیاپی شما اکنون: {streak}\n\n"
        )
    else:
        congrats_header = (
            "🎉 تبریک! چالش امروز با موفقیت ثبت شد ✅\n"
            f"سلسله روزهای پیاپی شما اکنون: {streak} 🔥\n\n"
        )

    difficulty_notice = {
        "increased": "عملکرد اخیرت عالی بوده است. چالش‌های بعدی دشوارتر خواهند بود.",
        "decreased": "با هم مبانی را تقویت می‌کنیم؛ چالش‌های بعدی کمی ساده‌تر خواهند بود تا با اطمینان بیشتری پیش بروی.",
    }.get(result.get("difficulty_change"), "")
    roadmap_notice = (
        "✅ مرحلهٔ مرتبط در مسیر یادگیری تکمیل شد. برای دیدن مرحلهٔ بعد /roadmap را بزن."
        if result.get("roadmap_node_completed")
        else ""
    )
    completion_notices = "\n\n".join(text for text in (roadmap_notice, difficulty_notice) if text)

    await clear_submission_state_if_current(state, submission_session_id)

    try:
        feedback_obj, used_local = await review_code_structured(
            user.id,
            dc.challenge_key,
            submission_text,
            user_level=user.experience_level or "junior",
            telegram_id=user.telegram_id,
            submission_event_id=result.get("processed_event_id"),
        )
        await update_progress(
            format_submission_feedback(feedback_obj, streak, used_local, score, reason)
            + (f"\n\n{completion_notices}" if completion_notices else ""),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Structured feedback failed after completion user_id=%s", user_id)
        await update_progress(
            congrats_header
            + "⚠️ متأسفانه تولید بازخورد AI فعلاً ممکن نیست — بعداً تلاش کن."
            + (f"\n\n{completion_notices}" if completion_notices else "")
        )


@router.message(StateFilter(ChallengeSubmission.awaiting_submission), ~F.text)
async def reject_unsupported_submission(message: Message):
    await message.answer(
        "این نوع پیام قابل ارسال نیست. کد را به‌صورت متن یا فایل با پسوند مجاز بفرست، یا «لغو عملیات» را بزن.",
        reply_markup=submission_keyboard(),
    )
