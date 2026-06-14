"""Seed the knowledge base with policy documents and FAQs (bilingual Arabic + English)."""
import os
import sys
import logging

# Add parent to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from src.db.database import DatabaseManager
from src.memory.memory_manager import MemoryManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

KNOWLEDGE_CHUNKS = [
    # ========== REFUND POLICY (English) ==========
    {
        "chunk_text": "Our refund policy allows returns within 30 days of delivery for most items. Items must be in original condition with all packaging. Digital products and personalized items are non-refundable.",
        "chunk_text_en": "Our refund policy allows returns within 30 days of delivery for most items. Items must be in original condition with all packaging. Digital products and personalized items are non-refundable.",
        "source": "refund_policy",
        "language": "en",
        "section": "general_policy",
    },
    {
        "chunk_text": "If your delivery is delayed by more than 3 days beyond the estimated delivery date, you are eligible for a $10 voucher as compensation. Contact support with your order ID to claim this. Full refunds for delays are only available after 14 days with no delivery update.",
        "chunk_text_en": "If your delivery is delayed by more than 3 days beyond the estimated delivery date, you are eligible for a $10 voucher as compensation. Contact support with your order ID to claim this. Full refunds for delays are only available after 14 days with no delivery update.",
        "source": "refund_policy",
        "language": "en",
        "section": "delay_policy",
    },
    {
        "chunk_text": "If your item arrives damaged, you are entitled to a full refund or replacement within 30 days of delivery. Take photos of the damage and contact support immediately. We will provide a prepaid return label.",
        "chunk_text_en": "If your item arrives damaged, you are entitled to a full refund or replacement within 30 days of delivery. Take photos of the damage and contact support immediately. We will provide a prepaid return label.",
        "source": "refund_policy",
        "language": "en",
        "section": "damaged_items",
    },
    {
        "chunk_text": "If you received the wrong item, you are eligible for a full refund or exchange within 30 days. We will arrange pickup of the incorrect item at no cost to you and ship the correct item immediately.",
        "chunk_text_en": "If you received the wrong item, you are eligible for a full refund or exchange within 30 days. We will arrange pickup of the incorrect item at no cost to you and ship the correct item immediately.",
        "source": "refund_policy",
        "language": "en",
        "section": "wrong_item",
    },
    {
        "chunk_text": "If an order is marked as lost by the shipping carrier, you are eligible for a full refund within 90 days. Please contact support to initiate a lost package investigation. The carrier investigation takes 5-7 business days.",
        "chunk_text_en": "If an order is marked as lost by the shipping carrier, you are eligible for a full refund within 90 days. Please contact support to initiate a lost package investigation. The carrier investigation takes 5-7 business days.",
        "source": "refund_policy",
        "language": "en",
        "section": "lost_orders",
    },
    {
        "chunk_text": "Changed your mind? You can return most items within 14 days for a partial refund. A restocking fee of up to $15 may apply. The item must be unopened and in original condition.",
        "chunk_text_en": "Changed your mind? You can return most items within 14 days for a partial refund. A restocking fee of up to $15 may apply. The item must be unopened and in original condition.",
        "source": "refund_policy",
        "language": "en",
        "section": "change_of_mind",
    },

    # ========== SHIPPING POLICY (English) ==========
    {
        "chunk_text": "Standard shipping takes 5-7 business days and costs $4.99. Express shipping takes 2-3 business days and costs $12.99. Free standard shipping on orders over $75.",
        "chunk_text_en": "Standard shipping takes 5-7 business days and costs $4.99. Express shipping takes 2-3 business days and costs $12.99. Free standard shipping on orders over $75.",
        "source": "shipping_policy",
        "language": "en",
        "section": "shipping_options",
    },
    {
        "chunk_text": "Tracking numbers are provided for all orders via email and SMS. You can track your order on our website or through the carrier's tracking portal. Tracking updates may take up to 24 hours to appear.",
        "chunk_text_en": "Tracking numbers are provided for all orders via email and SMS. You can track your order on our website or through the carrier's tracking portal. Tracking updates may take up to 24 hours to appear.",
        "source": "shipping_policy",
        "language": "en",
        "section": "tracking",
    },
    {
        "chunk_text": "We ship to all GCC countries, the United States, Canada, UK, and select European countries. International shipping to GCC takes 3-5 business days. Customs duties may apply for international orders outside GCC.",
        "chunk_text_en": "We ship to all GCC countries, the United States, Canada, UK, and select European countries. International shipping to GCC takes 3-5 business days. Customs duties may apply for international orders outside GCC.",
        "source": "shipping_policy",
        "language": "en",
        "section": "international",
    },

    # ========== REFUND POLICY (Arabic) ==========
    {
        "chunk_text": "تتيح سياسة الإرجاع لدينا إرجاع معظم المنتجات خلال 30 يومًا من تاريخ الاستلام. يجب أن تكون المنتجات بحالتها الأصلية مع جميع العبوات. المنتجات الرقمية والمخصصة غير قابلة للإرجاع.",
        "chunk_text_en": "Our refund policy allows returns within 30 days of delivery for most items. Items must be in original condition with all packaging. Digital products and personalized items are non-refundable.",
        "source": "refund_policy",
        "language": "ar",
        "section": "general_policy",
    },
    {
        "chunk_text": "إذا تأخر التسليم أكثر من 3 أيام عن التاريخ المتوقع، فأنت مؤهل للحصول على قسيمة بقيمة 10 دولارات كتعويض. اتصل بالدعم مع رقم طلبك للمطالبة. الاسترداد الكامل متاح فقط بعد 14 يومًا بدون تحديث للتسليم.",
        "chunk_text_en": "If delivery is delayed more than 3 days beyond estimated date, you are eligible for a $10 voucher. Full refunds available after 14 days with no delivery update.",
        "source": "refund_policy",
        "language": "ar",
        "section": "delay_policy",
    },
    {
        "chunk_text": "إذا وصل منتجك تالفًا، يحق لك استرداد كامل أو استبدال خلال 30 يومًا من الاستلام. التقط صورًا للضرر واتصل بالدعم فورًا. سنوفر لك ملصق إرجاع مدفوع مسبقًا.",
        "chunk_text_en": "If your item arrives damaged, you are entitled to a full refund or replacement within 30 days of delivery. Take photos and contact support for a prepaid return label.",
        "source": "refund_policy",
        "language": "ar",
        "section": "damaged_items",
    },
    {
        "chunk_text": "إذا استلمت منتجًا خاطئًا، فأنت مؤهل لاسترداد كامل أو استبدال خلال 30 يومًا. سنقوم بترتيب استلام المنتج الخاطئ بدون تكلفة وشحن المنتج الصحيح فورًا.",
        "chunk_text_en": "If you received the wrong item, you are eligible for a full refund or exchange within 30 days. We will arrange pickup of the incorrect item at no cost and ship the correct item.",
        "source": "refund_policy",
        "language": "ar",
        "section": "wrong_item",
    },
    {
        "chunk_text": "إذا تم تصنيف الطلب كمفقود من قبل شركة الشحن، فأنت مؤهل لاسترداد كامل خلال 90 يومًا. اتصل بالدعم لبدء تحقيق الطرد المفقود. يستغرق التحقيق 5-7 أيام عمل.",
        "chunk_text_en": "If an order is marked as lost by the carrier, you are eligible for a full refund within 90 days. Contact support to initiate a lost package investigation which takes 5-7 business days.",
        "source": "refund_policy",
        "language": "ar",
        "section": "lost_orders",
    },

    # ========== SHIPPING POLICY (Arabic) ==========
    {
        "chunk_text": "الشحن القياسي يستغرق 5-7 أيام عمل بتكلفة 4.99 دولار. الشحن السريع يستغرق 2-3 أيام عمل بتكلفة 12.99 دولار. شحن قياسي مجاني للطلبات التي تزيد عن 75 دولارًا.",
        "chunk_text_en": "Standard shipping takes 5-7 business days and costs $4.99. Express shipping takes 2-3 business days and costs $12.99. Free standard shipping on orders over $75.",
        "source": "shipping_policy",
        "language": "ar",
        "section": "shipping_options",
    },
    {
        "chunk_text": "يتم توفير أرقام التتبع لجميع الطلبات عبر البريد الإلكتروني والرسائل النصية. يمكنك تتبع طلبك على موقعنا أو من خلال بوابة التتبع الخاصة بشركة الشحن. قد تستغرق تحديثات التتبع حتى 24 ساعة للظهور.",
        "chunk_text_en": "Tracking numbers are provided for all orders via email and SMS. You can track your order on our website or through the carrier's tracking portal. Updates may take up to 24 hours.",
        "source": "shipping_policy",
        "language": "ar",
        "section": "tracking",
    },

    # ========== FAQ / TROUBLESHOOTING (English) ==========
    {
        "chunk_text": "Q: How do I reset my password? A: Go to the login page, click 'Forgot Password', enter your registered email, and follow the link sent to your inbox. The reset link expires in 1 hour. Check your spam folder if you don't see it.",
        "chunk_text_en": "Q: How do I reset my password? A: Go to the login page, click 'Forgot Password', enter your registered email, and follow the link sent to your inbox. The reset link expires in 1 hour.",
        "source": "faq",
        "language": "en",
        "section": "account",
    },
    {
        "chunk_text": "Q: How do I update my account information? A: Log into your account, go to Settings > Profile, and update your information. For email changes, you will need to verify your new email address. For address changes, orders already placed will ship to the original address.",
        "chunk_text_en": "Q: How do I update my account information? A: Log into your account, go to Settings > Profile, and update your information. Email changes require verification. Existing orders ship to the original address.",
        "source": "faq",
        "language": "en",
        "section": "account",
    },
    {
        "chunk_text": "Q: What payment methods do you accept? A: We accept Visa, Mastercard, American Express, Apple Pay, Google Pay, and PayPal. For GCC customers, we also accept Mada cards and STC Pay.",
        "chunk_text_en": "What payment methods do you accept? We accept Visa, Mastercard, American Express, Apple Pay, Google Pay, PayPal, Mada cards, and STC Pay.",
        "source": "faq",
        "language": "en",
        "section": "payments",
    },

    # ========== FAQ / TROUBLESHOOTING (Arabic) ==========
    {
        "chunk_text": "س: كيف أعيد تعيين كلمة المرور؟ ج: اذهب إلى صفحة تسجيل الدخول، اضغط 'نسيت كلمة المرور'، أدخل بريدك الإلكتروني المسجل، واتبع الرابط المرسل إلى بريدك. تنتهي صلاحية الرابط خلال ساعة واحدة.",
        "chunk_text_en": "Q: How do I reset my password? A: Go to the login page, click 'Forgot Password', enter your registered email, and follow the link. The link expires in 1 hour.",
        "source": "faq",
        "language": "ar",
        "section": "account",
    },
    {
        "chunk_text": "س: كيف أحدث معلومات حسابي؟ ج: سجل الدخول إلى حسابك، اذهب إلى الإعدادات > الملف الشخصي، وقم بتحديث معلوماتك. لتغيير البريد الإلكتروني، ستحتاج إلى التحقق من بريدك الجديد.",
        "chunk_text_en": "Q: How do I update my account? A: Log in, go to Settings > Profile, and update your information. Email changes require verification.",
        "source": "faq",
        "language": "ar",
        "section": "account",
    },
    {
        "chunk_text": "س: ما طرق الدفع المتاحة؟ ج: نقبل فيزا، ماستركارد، أمريكان إكسبريس، أبل باي، جوجل باي، باي بال، بطاقات مدى، و STC Pay.",
        "chunk_text_en": "What payment methods do you accept? We accept Visa, Mastercard, American Express, Apple Pay, Google Pay, PayPal, Mada, and STC Pay.",
        "source": "faq",
        "language": "ar",
        "section": "payments",
    },
]


def seed_knowledge_base(db_manager: DatabaseManager, memory_manager: MemoryManager):
    """Populate the knowledge base with policy documents and FAQs."""
    
    # Check if already seeded
    existing = db_manager.execute_query(
        "SELECT COUNT(*) as count FROM knowledge_base_embeddings"
    )
    if existing and existing[0]["count"] > 0:
        logger.info(
            f"Knowledge base already has {existing[0]['count']} chunks. Skipping seed."
        )
        return

    logger.info(f"Seeding knowledge base with {len(KNOWLEDGE_CHUNKS)} chunks...")
    
    for i, chunk in enumerate(KNOWLEDGE_CHUNKS):
        try:
            memory_manager.store_knowledge_chunk(
                chunk_text=chunk["chunk_text"],
                chunk_text_en=chunk["chunk_text_en"],
                source=chunk["source"],
                language=chunk["language"],
                section=chunk["section"],
            )
            logger.info(f"  [{i+1}/{len(KNOWLEDGE_CHUNKS)}] {chunk['source']}/{chunk['section']} ({chunk['language']})")
        except Exception as e:
            logger.error(f"  [{i+1}/{len(KNOWLEDGE_CHUNKS)}] FAILED: {e}")

    logger.info(f"Knowledge base seeded with {len(KNOWLEDGE_CHUNKS)} chunks")


if __name__ == "__main__":
    db = DatabaseManager()
    memory = MemoryManager(db)
    seed_knowledge_base(db, memory)
    db.close_all()
