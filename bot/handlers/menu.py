from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.ui.keyboards import HELP_BUTTON, main_menu_keyboard

router = Router()
fallback_router = Router(name="fallback")

HELP_TEXT = (
    "<b>راهنمای Dev Mentor</b>\n\n"
    "از منوی پایین می‌توانی به بخش‌های مختلف دسترسی داشته باشی:\n\n"
    "🎯 <b>چالش روز</b> — هر روز یک تمرین متناسب با سطح و زبانت دریافت کن.\n"
    "📨 <b>ارسال راه‌حل</b> — کد یا فایل تمرین را بفرست تا نتیجه و بازخوردش را ببینی.\n"
    "🧪 <b>بررسی کد</b> — کدت را جداگانه از نظر کیفیت، ساختار، خطاها و نکات امنیتی بررسی کن. کد اجرا نمی‌شود.\n"
    "🧭 <b>مسیر یادگیری</b> — یک مسیر مرحله‌به‌مرحله برای رسیدن به هدفت بساز.\n"
    "🧱 <b>پروژه‌های عملی</b> — پروژه بساز، مرحله‌ها را انجام بده و خروجی هر مرحله را ثبت کن.\n"
    "🎯 <b>سنجش مهارت</b> — با یک آزمون کوتاه، برآوردی از سطح فعلی مهارت‌هایت بگیر.\n"
    "🔁 <b>مرور مهارت‌ها</b> — مطالبی را که زمان مرورشان رسیده دوباره تمرین کن.\n"
    "📊 <b>مهارت‌ها و نقاط ضعف</b> — روند پیشرفت و موضوعاتی را که به تمرین بیشتری نیاز دارند ببین.\n"
    "📈 <b>پیشرفت من</b> — سابقهٔ تمرین‌ها و روزهای پیاپی فعالیتت را مرور کن.\n"
    "📊 <b>تحلیل یادگیری</b> — استمرار فعالیت، چالش‌ها، مهارت‌ها و پیشرفت مسیر و پروژه‌هایت را یک‌جا ببین.\n"
    "👤 <b>پروفایل من</b> — مشخصات و هدف یادگیری‌ات را ببین یا ویرایش کن.\n"
    "🧠 <b>راهنمای برنامه‌نویسی</b> — برای ادامهٔ مسیرت پیشنهادهای متناسب بگیر.\n"
    "🔎 <b>توضیح مخزن</b> — لینک یک مخزن عمومی GitHub را بفرست تا ساختارش را بررسی کنیم.\n"
    "🛠 <b>دستیار دیباگ</b> — در صورت فعال بودن دسترسی، قطعه‌کدهایت را برای پیدا کردن مشکل بررسی کن.\n\n"
    "برای شروع، یکی از گزینه‌های منوی پایین را انتخاب کن. فرمان‌های هر بخش هم در خود بات قابل استفاده‌اند."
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
            "به منوی اصلی برگشتی.\n\nاز گزینه‌های پایین، بخشی را که نیاز داری انتخاب کن.",
            reply_markup=main_menu_keyboard(),
        )


@fallback_router.message()
async def unsupported_message(message: Message):
    text = "این فرمان یا پیام را متوجه نشدم. از منوی پایین یکی از بخش‌ها را انتخاب کن یا /help را بزن."
    await message.answer(text, reply_markup=main_menu_keyboard())


@fallback_router.callback_query()
async def unsupported_callback(query: CallbackQuery):
    await query.answer("این دکمه دیگر فعال نیست. از منوی اصلی دوباره وارد آن بخش شو.", show_alert=True)
