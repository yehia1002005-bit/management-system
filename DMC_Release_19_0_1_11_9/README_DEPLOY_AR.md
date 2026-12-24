# نظام الإدارة المؤسسية — الإصدار 19.0.1.11.9

المطور وتهيئة النسخة العربية: Yahya alnajjar — y.alnajjar@outlook.sa.
حُفظت أسماء مطوري OCA الأصليين وتراخيصهم وحقوقهم.

## تصحيح الأخطاء التي ظهرت على Staging
* كانت حزمة CORE محدودة لا تشمل جميع وحدات التهيئة الاختيارية. الإصدار الحالي كامل: 32 وحدة، بما يشمل جميع الوحدات الممكن تشغيلها من إعدادات النظام (19 خياراً).
* تمت إضافة document_page_approval من OCA/knowledge المتوافق مع Odoo 19، وتعريب 64 مصطلحاً من قالب الإصدار 19.0 مع المحافظة على القوالب وحقولها.
* تمت إعادة تضمين إدارة البيئة، الصحة والسلامة، أمن المعلومات، المخاطر، الأحداث، مؤشرات OCA، تعليمات العمل والأدلة ذات الصلة.
* بيانات المطور محدثة في manifest لوحدات الإدارة الـ26 التي عُرّبت، وداخل إعدادات نظام الإدارة وإضافة DMC. تم حفظ المؤلفين الأصليين.
* لا تحتوي الحزمة على تطبيق البنادل، النقل أو المعدات، ولا على Odoo Core أو Enterprise.
* لا يوجد تغيير في قيود المخزون أو المحاسبة.

## خطوات نشر الإصدار
1. أوقف استخدام حزمة CORE السابقة للتثبيت الكامل. لا تحذف وحدات من مستودع Staging أو من قاعدة قائمة.
2. انسخ قاعدة Staging والملفات احتياطياً. فك الضغط خارج مستودعك.
3. انقل مجلدات الإضافات الـ32 إلى مسار الإضافات المعتمد، مع عدم تكرار أي اسم تقني أو استبدال تخصيصات أخرى دون المقارنة.
4. ادمج requirements.txt مع متطلبات المشروع (لا تستبدل المتطلبات السابقة). يعتمد openupgradelib على الهجرات الخاصة ببعض وحدات OCA.
5. تحقق من فرع Staging، أضف الملفات إلى Git (Add to VCS)، ثم راجع Commit وPush؛ لا ترفع ZIP نفسه ولا تنشر الإنتاج.
6. بعد نجاح Build، حدِّث قائمة التطبيقات في وضع المطور. أزل فلتر Apps وابحث عن dmc_trade_quality؛ حدّث الوحدة وmgmtsystem إن كانتا مثبتتين. ثم فعّل الخيارات المطلوبة في الإعدادات أو ثبّت الوحدات من Apps.
7. صفّر ذاكرة المتصفح عند الحاجة، وتحقق من الإصدار 19.0.1.11.9 واسم المطور في إعدادات الإدارة.
8. اختبر الخيارات المذكورة بالأسفل مع حساب مخوّل. اختبر حفظ الإعدادات، اعتماد وثيقة، الفحص واللوحات والأدوار. لا تستخدم admin/admin في الإنتاج.
9. لا تنتقل للإنتاج قبل اختبار نسخة الشركة الفعلية ونتيجة Build وUAT والنسخ الاحتياطية.

## وضع الاختبارات
{
  "commit": "38125d844c9b6d16429f829a55e3ec18eba730a1",
  "run_id": 51453127964,
  "platform": "Odoo 19 Community + PostgreSQL 16",
  "jobs": {
    "clean": {
      "id": 158999341543,
      "summary": [
        "2026-12-23T22:29:28.7808138Z 2026-12-23 22:29:28,780 1 INFO grcqa_db odoo.tests.result: 0 failed, 0 error(s) of 84 tests when loading database 'grcqa_db' ",
        "2026-12-23T22:29:30.5589076Z Verified Odoo tests: 84, failures: 0, errors: 0"
      ]
    },
    "upgrade": {
      "id": 158999342014,
      "summary": [
        "2026-12-23T22:29:27.5167315Z 2026-12-23 22:29:27,516 1 INFO grcqa_db odoo.tests.result: 0 failed, 0 error(s) of 84 tests when loading database 'grcqa_db' ",
        "2026-12-23T22:29:28.2954478Z Verified Odoo tests: 84, failures: 0, errors: 0"
      ]
    },
    "full_settings": {
      "id": 158999342052,
      "summary": [
        "2026-12-23T22:29:33.4284094Z 2026-12-23 22:29:33,427 1 INFO grcqa_db odoo.tests.result: 0 failed, 0 error(s) of 100 tests when loading database 'grcqa_db' ",
        "2026-12-23T22:29:34.6981191Z Verified Odoo tests: 100, failures: 0, errors: 0",
        "2026-12-23T22:29:36.4641710Z SETTINGS MODULES VERIFIED: 19 installed and enabled"
      ]
    }
  },
  "limitations": "Odoo.sh customer staging Build and company-data UAT not executed; document_page_approval localized manifest and Arabic catalog packaged after upstream code test."
}

اختبار Odoo.sh الفعلي وبيانات الشركة لا يزالان مسؤولية مرحلة Staging. وحدة اعتماد الوثائق في الحزمة مطابقة لمنطق المصدر المختبر مع تعريب إضافي وتغيير بيانات manifest فقط. هذه ليست شهادة مطابقة أو إثباتاً لجاهزية الإنتاج.

## جميع وحدات الإعدادات المشمولة
- document_page_approval
- document_page_environment_manual
- document_page_environmental_aspect
- document_page_health_safety_manual
- document_page_procedure
- document_page_quality_manual
- document_page_work_instruction
- mgmtsystem_action
- mgmtsystem_audit
- mgmtsystem_environment
- mgmtsystem_hazard
- mgmtsystem_health_safety
- mgmtsystem_info_security_manual
- mgmtsystem_information_security
- mgmtsystem_kpi
- mgmtsystem_nonconformity
- mgmtsystem_quality
- mgmtsystem_review
- mgmtsystem_security_event
