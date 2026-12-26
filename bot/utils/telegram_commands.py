from aiogram import Bot
from aiogram.types import BotCommand

async def set_bot_commands(bot: Bot):
    commands = [
        BotCommand(command="start", description="شروع و ثبت‌نام در ربات"),
        BotCommand(command="daily_challenge", description="دریافت چالش برنامه‌نویسی امروز"),
        BotCommand(command="challenge_done", description="ثبت انجام چالش امروز"),
        BotCommand(command="my_attempts", description="مشاهده تلاش‌ها و روزهای پیاپی تمرین"),
        BotCommand(command="analytics", description="گزارش تحلیلی روند یادگیری"),
        BotCommand(command="roadmap", description="مشاهده و مدیریت مسیر یادگیری"),
        BotCommand(command="skills", description="مشاهده مهارت‌ها و نقاط نیازمند تمرین"),
        BotCommand(command="review", description="بررسی مستقل کد ارسالی"),
        BotCommand(command="assess", description="سنجش هوشمند و تطبیقی مهارت‌ها"),
        BotCommand(command="review_skills", description="مرور فاصله‌دار مهارت‌های سررسیدشده"),
        BotCommand(command="projects", description="انتخاب و مدیریت پروژه‌های عملی"),
        BotCommand(command="project", description="مشاهدهٔ پیشرفت پروژه‌های من"),
        BotCommand(command="cancel", description="لغو عملیات جاری"),
        BotCommand(command="advice", description="دریافت راهنمایی و منتورینگ"),
        BotCommand(command="profile", description="مشاهده یا ویرایش پروفایل"),
        BotCommand(command="explain_github", description="ارسال لینک GitHub برای توضیح پروژه"),
        BotCommand(command="debug", description="حالت دیباگ کد — تحلیل و اصلاح کد ارسالی"),
        BotCommand(command="menu", description="نمایش منوی کامل دستورات"),
        BotCommand(command="help", description="راهنمای استفاده و فرمان‌ها"),
    ]

    await bot.set_my_commands(commands)
