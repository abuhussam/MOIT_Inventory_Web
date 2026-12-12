# E1/E2 — أدلة الواجهة
أضيف اختبار Chromium/Firefox للرسم الفعلي مع fixture صناعي، يتطلب صور dark/light 1366 وlight 360 لكل متصفح تحت browser-evidence/sovereign. اختبارات أخرى على حالات refresh/export والتقييم. الصور لم تُفحص بصريًا بعد، لا شهادة شاملة، ولا قبل/بعد لكل شاشة. راجع artifact navigation-evidence في أحدث CI بعد انتهائه.

Run 48891520092 on 8319e0f: browser financial UX contracts and reference view layout steps succeeded. Full browser job was not yet complete at observation. Manual inspection of the six new images still not performed; no before/after whole-screen certification.

## Deep Finalization — مراجعة الأدلة الفعلية
- مرجع الصور: run 48891520092 / artifact 16579815917 / SHA 8319e0fcabe24ecfe76ecf2cdad8263fc21cbc1f. ZIP SHA256: dd277b4e7fc0a78c3dcb0e6bf815f707a595f2044e917cd71a7d915de558cde3. 86 PNG، 800 تنقل/تخطيط ناجحة.
- فحص عينة Chromium/Firefox للمؤشرات 360 و1366 وعينة Dashboard/Items/Reports/SalesInvoices على Chromium 390/1366. صورة Chromium light-360 الطويلة تحتوي مساحات بيضاء/بطاقات ناقصة مقارنة بFirefox. كثافة رأس الهاتف والتبويبات تقلل مساحة البيانات. ليست شهادة شاملة لكل الصور.
- تخفيف blur و3D وwill-change على الهاتف وتبويبات أفقية مع تركيز لوحة المفاتيح. التجربة المحلية Chromium من ZIP السابق مع CSS الجديد: ثماني بطاقات ظاهرة عند التمرير؛ baseline المحلي أيضًا أظهر الثماني، لذا لم يُعَد إنتاج خلل الالتقاط محليًا ولا يُدّعى إثبات السبب الجذري. يلزم فحص الصور الجديدة من CI.
- acceptance/v1902/browser_navigation.py أصبح يحفظ لقطات viewport ناجحة لكل شاشة في ثيمين ومقاسين ومتصفحين، مع SHA256 لكل صورة، ويصدر ALL_SCREENS_CONTROL_MATRIX.csv؛ لا يفتح كل حوار فرعي ولا ينفذ CRUD. القياس المتوقع 320 صورة إن اكتملت 40 شاشة × 2 × 2 × 2. لا PASS قبل تشغيله.

## مراجعة baseline 0a74279
Artifact 16607368572: 320/320 image hashes match; 800/800 layouts; 20/20 ExecutiveKPIs cases contain 11 controls. ArchiveReports renders cards without controls. Reviewed contact sheets on Chromium desktop dark/light and mobile light and Firefox desktop light/mobile dark. This is a broad viewport review only, not all screenshots at full resolution or subdialog and zoom certification.
