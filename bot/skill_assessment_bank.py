"""Curated adaptive placement questions for the Smart Skill Assessment.

Each supported skill has easy, medium, and hard questions. The medium items
retain the original Phase 1 baseline questions for continuity.
"""

DIFFICULTY_ORDER = ("easy", "medium", "hard")
DIFFICULTY_LABELS = {
    "easy": "آسان",
    "medium": "متوسط",
    "hard": "پیشرفته",
}
SKILL_KEYS = (
    "data_structures",
    "algorithm_complexity",
    "oop",
    "error_handling",
    "testing",
    "security",
)

QUESTION_BANK = (
    {
        "id": "data_structures_easy",
        "skill": "data_structures",
        "difficulty": "easy",
        "prompt": "برای بررسی چندبارهٔ عضویت یک مقدار در فهرست، کدام ساختار معمولاً مناسب‌تر است؟",
        "options": {
            "a": "یک set برای نگهداری مقادیر یکتا.",
            "b": "یک رشتهٔ بلند از همهٔ مقادیر.",
            "c": "یک فهرست تازه برای هر جست‌وجو.",
            "d": "یک عدد صحیح برای شمارش اندیس‌ها.",
        },
        "correct": "a",
        "explanation": "set برای عضویت‌سنجی سریع و نگهداری مقادیر یکتا طراحی شده است.",
    },
    {
        "id": "data_structures_medium",
        "skill": "data_structures",
        "difficulty": "medium",
        "prompt": "برای تشخیص وجود مقدار تکراری در یک فهرست بزرگ، کدام روش معمولاً زمان اجرای بهتری دارد؟",
        "options": {
            "a": "برای هر مقدار، کل فهرست را دوباره پیمایش کنیم.",
            "b": "مقادیر دیده‌شده را در یک set نگه داریم.",
            "c": "فهرست را چند بار مرتب کنیم.",
            "d": "همهٔ مقادیر را به رشته تبدیل کنیم.",
        },
        "correct": "b",
        "explanation": "مجموعه (set) معمولاً بررسی عضویت را با هزینهٔ میانگین ثابت انجام می‌دهد.",
    },
    {
        "id": "data_structures_hard",
        "skill": "data_structures",
        "difficulty": "hard",
        "prompt": "برای پیاده‌سازی یک صف با درج و حذف از دو سر در زمان ثابت، کدام انتخاب مناسب‌تر است؟",
        "options": {
            "a": "یک فهرست پیوندی یک‌طرفه بدون اشاره‌گر انتهایی.",
            "b": "یک آرایهٔ مرتب که بعد از هر حذف جابه‌جا شود.",
            "c": "یک deque با پشتیبانی از عملیات دو سر.",
            "d": "یک set که ترتیب ورود را حفظ نمی‌کند.",
        },
        "correct": "c",
        "explanation": "deque برای افزودن و حذف از ابتدا و انتهای صف با هزینهٔ ثابت طراحی شده است.",
    },
    {
        "id": "algorithm_complexity_easy",
        "skill": "algorithm_complexity",
        "difficulty": "easy",
        "prompt": "اگر یک حلقه دقیقاً یک‌بار روی n عضو حرکت کند، مرتبهٔ زمانی آن چیست؟",
        "options": {"a": "O(1)", "b": "O(log n)", "c": "O(n)", "d": "O(n²)"},
        "correct": "c",
        "explanation": "تعداد عملیات متناسب با تعداد n عضو رشد می‌کند.",
    },
    {
        "id": "algorithm_complexity_medium",
        "skill": "algorithm_complexity",
        "difficulty": "medium",
        "prompt": "اگر دو حلقهٔ تو در تو هرکدام روی n عضو اجرا شوند، مرتبهٔ زمانی معمول الگوریتم چیست؟",
        "options": {"a": "O(1)", "b": "O(log n)", "c": "O(n)", "d": "O(n²)"},
        "correct": "d",
        "explanation": "در حالت معمول، n بار پیمایش داخلی برای هر یک از n عضو بیرونی انجام می‌شود.",
    },
    {
        "id": "algorithm_complexity_hard",
        "skill": "algorithm_complexity",
        "difficulty": "hard",
        "prompt": "الگوریتمی ابتدا ورودی را مرتب می‌کند و سپس برای هر عضو یک جست‌وجوی دودویی انجام می‌دهد. مرتبهٔ زمانی غالب چیست؟",
        "options": {"a": "O(n)", "b": "O(n log n)", "c": "O(n²)", "d": "O(log n)"},
        "correct": "b",
        "explanation": "مرتب‌سازی O(n log n) است و n جست‌وجوی دودویی نیز O(n log n) هزینه دارد.",
    },
    {
        "id": "oop_easy",
        "skill": "oop",
        "difficulty": "easy",
        "prompt": "در برنامه‌نویسی شیءگرا، یک کلاس معمولاً چه چیزی را تعریف می‌کند؟",
        "options": {
            "a": "فقط یک فایل برای ذخیرهٔ متن.",
            "b": "قالبی برای داده و رفتار مرتبط.",
            "c": "فقط یک متغیر سراسری.",
            "d": "یک دستور برای پایان برنامه.",
        },
        "correct": "b",
        "explanation": "کلاس داده‌ها و رفتار مرتبط را در قالبی برای ساخت نمونه‌ها تعریف می‌کند.",
    },
    {
        "id": "oop_medium",
        "skill": "oop",
        "difficulty": "medium",
        "prompt": "کدام گزینه نمونهٔ بهتری از کپسوله‌سازی (Encapsulation) است؟",
        "options": {
            "a": "قرار دادن تمام داده‌ها در متغیرهای عمومی و قابل تغییر.",
            "b": "دسترسی مستقیم همهٔ بخش‌ها به جزئیات داخلی شیء.",
            "c": "محدود کردن تغییر وضعیت داخلی از طریق یک رابط مشخص و کنترل‌شده.",
            "d": "نوشتن تمام منطق برنامه در یک تابع سراسری.",
        },
        "correct": "c",
        "explanation": "کپسوله‌سازی تغییر وضعیت و جزئیات داخلی را پشت یک رابط روشن نگه می‌دارد.",
    },
    {
        "id": "oop_hard",
        "skill": "oop",
        "difficulty": "hard",
        "prompt": "دو کلاس رفتار مشترکی دارند اما رابطهٔ «نوعی از» میان آن‌ها وجود ندارد. برای اشتراک رفتار و کاهش وابستگی، معمولاً چه رویکردی مناسب‌تر است؟",
        "options": {
            "a": "ساخت یک زنجیرهٔ ارث‌بری عمیق.",
            "b": "کپی کردن منطق در هر دو کلاس.",
            "c": "استفاده از ترکیب (composition) و واگذاری رفتار به یک مؤلفه.",
            "d": "تبدیل همهٔ متدها به متغیرهای سراسری.",
        },
        "correct": "c",
        "explanation": "Composition اجازه می‌دهد رفتار مشترک بدون تحمیل رابطهٔ ارث‌بری استفاده شود.",
    },
    {
        "id": "error_handling_easy",
        "skill": "error_handling",
        "difficulty": "easy",
        "prompt": "اگر ورودی کاربر به‌جای عدد، متن نامعتبر باشد، برنامه بهتر است چه کند؟",
        "options": {
            "a": "خطا را پنهان کند و برنامه را با مقدار تصادفی ادامه دهد.",
            "b": "ورودی را اعتبارسنجی کند و پیام قابل‌فهم بدهد.",
            "c": "کل برنامه را بدون پیام ببندد.",
            "d": "همیشه صفر برگرداند.",
        },
        "correct": "b",
        "explanation": "اعتبارسنجی ورودی و پیام روشن، خطا را قابل‌فهم و قابل‌بازیابی می‌کند.",
    },
    {
        "id": "error_handling_medium",
        "skill": "error_handling",
        "difficulty": "medium",
        "prompt": "تابعی که رشته را به عدد تبدیل می‌کند ممکن است با ValueError روبه‌رو شود. بهترین واکنش چیست؟",
        "options": {
            "a": "گرفتن Exception و نادیده گرفتن همهٔ خطاها.",
            "b": "گرفتن ValueError و مدیریت ورودی نامعتبر.",
            "c": "خاموش کردن خطاها در کل برنامه.",
            "d": "برگرداندن عدد صفر بدون بررسی.",
        },
        "correct": "b",
        "explanation": "گرفتن استثنای مشخص باعث می‌شود خطاهای نامرتبط پنهان نشوند.",
    },
    {
        "id": "error_handling_hard",
        "skill": "error_handling",
        "difficulty": "hard",
        "prompt": "در یک عملیات چندمرحله‌ای، مرحلهٔ دوم شکست می‌خورد اما مرحلهٔ اول منبعی مانند فایل یا تراکنش باز کرده است. الگوی مناسب چیست؟",
        "options": {
            "a": "نادیده گرفتن خطا و ادامهٔ مراحل بعدی.",
            "b": "گرفتن BaseException و خالی گذاشتن finally.",
            "c": "استفاده از context manager یا finally برای آزادسازی قطعی منبع و سپس انتشار/مدیریت خطا.",
            "d": "تکرار نامحدود عملیات بدون محدودیت.",
        },
        "correct": "c",
        "explanation": "مدیریت چرخهٔ عمر منبع تضمین می‌کند حتی هنگام خطا منابع آزاد شوند.",
    },
    {
        "id": "testing_easy",
        "skill": "testing",
        "difficulty": "easy",
        "prompt": "هدف اصلی یک تست واحد (unit test) چیست؟",
        "options": {
            "a": "بررسی یک رفتار کوچک و مشخص به‌صورت مستقل.",
            "b": "اجرای دستی کل برنامه در محیط تولید.",
            "c": "جایگزین کردن مستندات پروژه.",
            "d": "اطمینان از ظاهر رابط کاربری در همهٔ مرورگرها.",
        },
        "correct": "a",
        "explanation": "تست واحد رفتار یک بخش کوچک را با ورودی و خروجی قابل‌کنترل بررسی می‌کند.",
    },
    {
        "id": "testing_medium",
        "skill": "testing",
        "difficulty": "medium",
        "prompt": "برای تابعی که مجموع اعداد یک فهرست را برمی‌گرداند، کدام مجموعهٔ تست مفیدتر است؟",
        "options": {
            "a": "فقط یک فهرست معمولی با چند عدد مثبت.",
            "b": "فقط یک فهرست بزرگ.",
            "c": "فهرست معمولی، خالی، تک‌عضوی و شامل عدد منفی.",
            "d": "چند بار اجرای همان ورودی.",
        },
        "correct": "c",
        "explanation": "حالت‌های مرزی و ورودی‌های متفاوت احتمال کشف خطا را بیشتر می‌کنند.",
    },
    {
        "id": "testing_hard",
        "skill": "testing",
        "difficulty": "hard",
        "prompt": "یک تابع در تست واحد درست کار می‌کند اما گاهی در تعامل چند سرویس خطا می‌دهد. کدام تست بیشترین ارزش افزوده را دارد؟",
        "options": {
            "a": "تکرار همان تست واحد با نامی متفاوت.",
            "b": "تست یکپارچه‌سازی با مرزهای سرویس و وابستگی‌های واقعی یا کنترل‌شده.",
            "c": "حذف تست واحد چون کافی نبوده است.",
            "d": "افزایش تعداد assertهای نامرتبط در یک تست.",
        },
        "correct": "b",
        "explanation": "تست یکپارچه‌سازی تعامل واقعی بین اجزا و قراردادهای میان آن‌ها را بررسی می‌کند.",
    },
    {
        "id": "security_easy",
        "skill": "security",
        "difficulty": "easy",
        "prompt": "کدام کار برای ذخیرهٔ رمز عبور کاربران مناسب‌تر است؟",
        "options": {
            "a": "ذخیرهٔ متن خام رمز عبور.",
            "b": "رمزگذاری Base64 و ذخیرهٔ نتیجه.",
            "c": "ذخیره با الگوریتم مخصوص هش رمز عبور و salt مناسب.",
            "d": "ارسال رمز عبور به log برای عیب‌یابی.",
        },
        "correct": "c",
        "explanation": "رمز عبور باید با الگوریتم‌های مخصوص password hashing و salt ذخیره شود، نه به‌صورت متن خام.",
    },
    {
        "id": "security_medium",
        "skill": "security",
        "difficulty": "medium",
        "prompt": "برای ساخت پرس‌وجوی SQL که ورودی کاربر را شامل می‌شود، کدام روش امن‌تر است؟",
        "options": {
            "a": "چسباندن مستقیم ورودی کاربر به رشتهٔ SQL.",
            "b": "حذف فاصله‌ها و کوتیشن‌ها از ورودی با replace.",
            "c": "استفاده از پارامترهای bind شده یا ORM با پارامترگذاری امن.",
            "d": "رمزگذاری Base64 ورودی و چسباندن آن به SQL.",
        },
        "correct": "c",
        "explanation": "پارامترگذاری امن، دادهٔ کاربر را از ساختار دستور SQL جدا می‌کند.",
    },
    {
        "id": "security_hard",
        "skill": "security",
        "difficulty": "hard",
        "prompt": "یک endpoint شناسهٔ شیء را از URL می‌گیرد و رکورد را برمی‌گرداند. احراز هویت کاربر انجام شده است؛ چه کنترل دیگری لازم است؟",
        "options": {
            "a": "کافی است شناسه عددی باشد.",
            "b": "بررسی مجوز دسترسی کاربر به همان شیء در سمت سرور.",
            "c": "پنهان کردن شناسه در رابط کاربری.",
            "d": "استفاده از HTTPS به‌تنهایی.",
        },
        "correct": "b",
        "explanation": "احراز هویت هویت را مشخص می‌کند، اما مجوز شیء باید جداگانه بررسی شود تا IDOR رخ ندهد.",
    },
)

QUESTIONS_BY_ID = {question["id"]: question for question in QUESTION_BANK}
QUESTIONS_BY_SKILL = {
    skill: {
        difficulty: next(
            question["id"]
            for question in QUESTION_BANK
            if question["skill"] == skill and question["difficulty"] == difficulty
        )
        for difficulty in DIFFICULTY_ORDER
    }
    for skill in SKILL_KEYS
}
# Phase 1 compatibility: the original six medium questions remain available.
QUESTIONS = tuple(
    QUESTIONS_BY_ID[QUESTIONS_BY_SKILL[skill]["medium"]]
    for skill in SKILL_KEYS
)


def public_question(index: int) -> dict:
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(QUESTIONS):
        raise IndexError("Assessment question index is out of range.")
    return public_adaptive_question(QUESTIONS[index]["id"], index, len(QUESTIONS))


def public_adaptive_question(question_id: str, index: int, total: int) -> dict:
    question = QUESTIONS_BY_ID.get(question_id)
    if question is None:
        raise KeyError(f"Unknown assessment question: {question_id}")
    return {
        "index": index,
        "total": total,
        "question_id": question_id,
        "skill_key": question["skill"],
        "skill_name": question["skill"].replace("_", " "),
        "difficulty": question["difficulty"],
        "prompt": question["prompt"],
        "options": dict(question["options"]),
    }
