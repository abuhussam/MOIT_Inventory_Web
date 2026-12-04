# المرحلة الثالثة — إعداد التحقق المتكامل، غير معتمد

**NO-GO للإنتاج.** المرحلة الثانية لا تزال مفتوحة. هذه تجهيزات واختبارات تمهيدية للمرحلة الثالثة، لا تجاوز لبوابة P0/P1. لا تعديل لمخطط SQL أو لبيانات الإنتاج.

## أدلة وامتداد الاختبارات
- آخر تشغيل كامل ناجح: 47235628016 على 2dec81d...؛ آخر تشغيل مكتمل 47261658161 على 8b177a9... أخفق في شرط اعتراض طلب Firefox. راجع سجل المرحلة الثانية، ولا تُسقط أدلة بصمة سابقة على المرشح الجديد.
- 117a42b: حمل مختلط 1/5/10/20 جلسة مصادق عليها، قارئ لا يملك الترحيل وكاتب، قياس P50/P95/max وthroughput لكل مهمة، مطابقة مستقلة لعدد المستندات والحركات والقيود وWAC والذمم. حجم المختبر صغير، لا اعتماد لحمل 1k/10k/100k أو التشغيل المستمر.
- 117a42b: استعادة SQL حقيقية داخل قاعدة مولدة للمختبر؛ مقارنة صفوف الجداول المالية وبصماتها والمرفقات قبل النسخة وبعد الاستعادة، DBCC CHECKDB، MULTI_USER، تسجيل الدخول والتقرير بعد الاستعادة، قياس زمن النسخ والاستعادة. لا ادعاء RTO/RPO أو PITR، ولا اختبار انقطاع الاستعادة حتى الآن.
- 210701a: تحقق من SQL2014 Express تحديداً، وليس SQL2014 بإصدار آخر أو SQL2022 compatibility 120. مخرجات CI تشمل source-sha.txt وruntime-environment.json. نتائج جديدة قيد الاختبار.

## مختبر Windows الفعلي
شغّل من checkout مطابق للبصمة على جهاز اختبار مستقل، مع Python والمتطلبات وODBC وPlaywright Chromium/Firefox مثبّتة، وحساب Windows له الصلاحيات اللازمة فقط في مثيل الاختبار. يحتاج حساب خدمة SQL صلاحية مجلد النسخ الاحتياطي. لا تستخدم مثيل الإنتاج.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\acceptance\v191\phase3\Run-Isolated-SQL2014.ps1 -Server '.\SQLEXPRESS' -ConfirmIsolatedLab
````
اسم المثيل مثال، لا يُفترض أنه اسم مثيل المستخدم. السكربت يولد أسماء قواعد الاختبار، يتحقق من نسخة المحرك والإصدار، يرفض ملفات مصدر متغيرة، ويوقف عند أي فشل. يحفظ الأدلة وبصمتها في local-acceptance-v191-* (لا ترفع BAK أو بيانات إنتاج أو أسرار). لا يشغل أو يعدل قاعدة إنتاج ولا يعلن GoldMaster.

## شروط القبول المتبقية
راجع RELEASE_GATES.json. لا اعتماد إنتاجي قبل إغلاق P0/P1، واختبار الاسترداد الكامل بعد انتهاء الجلسة وتعدد التبويبات، والتحقق من بيانات تاريخية مأهولة، والأذونات لكل العناصر، وقياس الأحمال التمثيلية ومقارنة الأداء، واختبارات التعافي الكامل على المحرك المستهدف، وتدقيق حزمة التوزيع. 


## Latest evidence checkpoint
See phase2/STATUS_AR.md and FINAL_ACCEPTANCE_REPORT.md. All metrics retain their original SHA. Previous integrated success 47264051703; new partial run 47265266468 verified SQL/regression/navigation while DOM job is still unresolved. New source changes and tests have no acceptance result at publication. Phase 3 cannot be formally closed; target SQL2014 Express is unavailable, and full mandatory matrix has not been executed.