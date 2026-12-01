# مصفوفة إصلاحات وبوابات القبول — الإصدار المرشح v19.0.1-rc

خط الأساس: `Inventory_Archive_Web_v19_0_Full_Release.zip` (`SHA-256`: `096128221b076bfece095c93e04ebad5ee8bdd998acb9ff97ae3f143ecf6d847`).

| العيب | الوصف قبل الإصلاح (v19.0) | الإصلاح المنفّذ (v19.0.1-rc) | اختبار الانحدار | الحالة |
|---|---|---|---|---|
| الإصلاح 1 | سند قبض/صرف بقيمة 1,100 مع عتبة 1,000 ترحّل مباشرة بحالة `POSTED` | إخضاع `create_voucher` في `treasury_store.py` لبوابة `approvals.requires_approval(amt_b)`، حفظ السند بحالة `PENDING_APPROVAL` بصفر أثر، والترحيل الذري عبر `post_pending_voucher` عند اعتماد مراجع ثانٍ | `test_fix1_treasury_maker_checker_boundaries_and_concurrency` | اجتاز Demo |
| الإصلاح 2 | فاتورة 2,760 + إشعار دائن 920 بقي رصيدها في أعمار الديون 2,760 بدل 1,840 | خصم إشعارات `CREDIT_NOTE`/`DEBIT_NOTE` في `fin_reports_store.py` و`treasury_store.py` و`sales_store.py` و`purchasing_store.py` حسب تاريخ السريان + إضافة عكس المرتجع `reverse_sales_return`/`reverse_purchase_return` | `test_fix2_sales_and_purchase_return_ar_ap_aging_5day_lifecycle_and_overcollection_block` | اجتاز Demo |
| الإصلاح 3 | فشل كتابة تدقيق المرتجع أبقى رأس المرتجع وسطره بلا تراجع | إدراج كافة مجموعات v19 التسع في `FINANCIAL_FIELDS` داخل `app/posting_transaction.py` لضمان Rollback ذري كامل | `test_fix3_atomic_rollback_on_injected_failure_in_returns_and_assets` | اجتاز Demo |
| الإصلاح 4 | فاتورة مختلطة (100 خاضع 15% + 100 معفى) أخرجت ضريبة 30 وإجمالي 230 بدل 15 و215 | بناء `compute_lines_vat` على مستوى السطر + `sql/024_v1901_Patch.sql` + لقطة ضريبة السطر في البيع والشراء والمرتجع وإقرار الضريبة | `test_fix4_line_level_mixed_vat_sales_purchases_returns_and_vat_return` | اجتاز Demo |
| الإصلاح 5 | أصل 100 / 3 أشهر بقي برصيد دفتري 0.0001 وحالة `ACTIVE` بعد 3 أقساط | احتساب القسط الأخير في `assets_store.py` وفق رقم الشهر المجدول (`rem_depr = 33.3334`) وإغلاقه `FULLY_DEPRECIATED` + نقطة كشف الأصول القديمة `/api/assets/residual-rounding` | `test_fix5_fixed_assets_last_installment_closure_100_over_3_and_residual_diagnostic` | اجتاز Demo |
| SQL 2014 + الطباعة | لم يتوفر خادم SQL Server 2014 حي أو طابعة فعلية في بيئة Linux المعزولة | تسليم الحزمة بصيغة `RC` مع إجراءات الترقية والاختبار المعملي على Windows | فحص مختبر Windows | **معلّق مع السبب** |
