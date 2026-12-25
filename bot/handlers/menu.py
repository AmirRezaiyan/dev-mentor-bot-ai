from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.ui.keyboards import HELP_BUTTON, main_menu_keyboard

router = Router()
fallback_router = Router(name="fallback")

HELP_TEXT = (
    "<b>راهنمای Dev Mentor</b>\n\n"
    "🎯 چالش روز: دریافت تمرین متناسب با پروفایل\n"
    "🧪 بررسی کد: بازبینی مستقل کد از نظر کیفیت، باگ، امنیت و تست\n"
    "🎯 سنجش مهارت: آزمون کوتاه برای تخمین سطح فعلی\n"
    "🔁 مرور مهارت‌ها: یادآوری فعال مهارت‌ها در فاصله‌های زمان‌بندی‌شده\n"
    "🧱 پروژه‌های عملی: ساخت پروژه و ثبت خروجی مرحله‌به‌مرحله\n"
    "📨 ارسال راه‌حل: بررسی و ثبت تمرین امروز\n"
    "📈 پیشرفت: مرور تلاش‌ها و تداوم\n"
    "👤 پروفایل: دیدن یا ویرایش مشخصات\n"
    "🧠 راهنمای برنامه‌نویسی: دریافت پیشنهاد شخصی\n"
    "🔎 توضیح مخزن: ارسال لینک عمومی GitHub\n"
    "🛠 دستیار دیباگ: تحلیل کد برای کاربران مجاز\n\n"
    "همچنین می‌توانی از فرمان‌های /daily_challenge، /challenge_done، /my_attempts، "
    "/profile، /review، /assess، /review_skills، /skills، /projects، /project، /advice، /explain_github و /debug استفاده کنی."
)


@router.message(Command("menu", "help"))
@router.message(F.text == HELP_BUTTON)
async def menu_handler(message: Message):
    await message.answer(
        HELP_TEXT,
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(),
    )


@router.callback_query(F.data == "nav:menu")
async def menu_callback(query: CallbackQuery):
    await query.answer()
    if query.message:
        await query.message.answer(
            "منوی اصلی\n\nیک بخش را برای ادامه انتخاب کن.",
            reply_markup=main_menu_keyboard(),
        )


@fallback_router.message()
async def unsupported_message(message: Message):
    text = "این پیام یا فرمان را نشناختم. از منو یک بخش را انتخاب کن یا /help را بزن."
    await message.answer(text, reply_markup=main_menu_keyboard())


@fallback_router.callback_query()
async def unsupported_callback(query: CallbackQuery):
    await query.answer("این گزینه دیگر در دسترس نیست. از منوی اصلی ادامه بده.", show_alert=True)
