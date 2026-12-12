# إغلاق فشل CI — 12 ديسمبر 2026
## السبب الأول
Run 48895531206 / job 150372925219: curl exit 22, HTTP403 من packages.microsoft.com أثناء تنزيل bootstrap لحزمة ODBC، قبل بدء SQL. لا دليل على خطأ مالي في هذه الدورة. إعادة المهام على نفس SHA fad9d13 نجحت 6/6. أضيفت في 8aff0f6 إعادة محاولة محدودة والتحقق من تعريف Microsoft الرسمي المثبت، ولا يسمح بتجاوز SQL عند فشل الإعداد.
## السبب الثاني
Run 48950527068 / job 150556375746: tests/test_erp_v140_master_audit.py:120، AssertionError 7 != 2. تقرير Excel توسع من صفحتين إلى سبع؛ الاختبار القديم لم يطابق العقد الجديد. 8dabb18 يثبت أسماء الصفحات السبع وترتيبها وRTL ومطابقة القيم بالمصدر، ولا يحذف اختبار دورة ERP الكاملة. SQL في تلك الدورة نجح بما فيه اختبار KPI المستقل مرتين.
## التحقق النهائي على كود 8dabb18eff93c20bed1bef646b8134a623bc9314
Run 48950936571: 6/6 PASS. 455 regression: 454 PASS، صفر FAIL، 1 native skip. HTTP record scope tests ok. Chromium/Firefox: 800 layout/navigation PASS مع شرط اكتمال مؤشر KPI قبل التقاط الصور. SQL2022 Developer 16.0.4335.5 compatibility 120: اختبار KPI مستقل وExcel PASS مرتين، اختبار archive ACL بعد الحذف PASS مرتين، استعادة SQL040 مرتين (31 جدولاً، DBCC 0، 3.587s لكل تجربة). Release job نجح وأصدر RC_WITH_BLOCKERS وليس اعتماد الإنتاج.
## الأدلة
- https://github.com/abuhussam/MOIT_Inventory_Web/actions/runs/48950936571
- Navigation artifact 16606548550: SHA256 5692a117007a41167d4d243711d85d8c3d9978717c606cccd6bf86325aab2ed5، 412 ملفًا مرفوعًا، لم تُفحص الصور الجديدة يدويًا جميعها.
- Release artifact 16607521214.
## الحدود
توثيق لاحق فقط؛ نتائج الاختبار مرتبطة بـSHA الكود أعلاه. لا تغيير سياسات أو تفعيل pilot أو قاعدة الإنتاج أو main. G4/E1/E2/E3 لا تزال مفتوحة للنطاقات غير المختبرة؛ SQL2014 الأصلي والأجهزة والاعتماد الميداني ليست مثبتة.
