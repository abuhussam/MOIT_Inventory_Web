# تقرير القبول الفني — المنظومة الموحدة (`Inventory_Archive_Web v19.0.1-rc2`)

## 1. قرار الإصدار ونطاق التحقق
* **الإصدار المُسلَّم**: `v19.0.1-rc2` (مرشح إصدار تصحيحي ثانٍ — يُرقّى إلى `v19.0.1 Final` فور اجتياز بوابتي مختبر **SQL Server 2014 (توافق 120)** و**الطباعة المادية 80mm/A4** في بيئة Windows).
* **نسخة الأساس المتحقَّق منها**: `Inventory_Archive_Web_v19_0_1_RC.zip` (`SHA-256: f69c78170a6eb959fb88b8c753456f6f994f56af5b0f3d5a8d35e922ff23d88d`، `846,597` بايت، `230` ملفًا).
* **العيوب التي أُغلقت في `v19.0.1-rc2`**:
  1. **توحيد مالك المعاملة في SQL Server لعكس وإنشاء المرتجعات**: تمرير اتصال `pyodbc` واحد (`conn`) عبر `app/returns_store.py`, `app/ops_store.py`, `app/gl_store.py`, `app/purchasing_store.py`, `app/db.py` (`write_audit_log`) و`app/approvals_store.py`، بحيث لا ينفّذ أي مساعد `commit()` أو `rollback()` أو `close()` إلا إذا كان هو مالك الاتصال (`owns_conn = conn is None`)، مع قفل صف `WITH (UPDLOCK, HOLDLOCK)` وفحص `WHERE Status = N'POSTED'` والتحقق من `cur.rowcount == 1`.
  2. **إصلاح مطابقة الأستاذ للقيود المعكوسة في إقرار الضريبة (`app/vat_engine.py`)**: تضمين قيود `REVERSED` بجانب `POSTED` عند احتساب حركة حسابي ضريبة المخرجات (`210401`) والمدخلات (`1107`) بما يطابق معيار القيد العكسي غير القابل للتعديل (`app/gl_store.py`).
  3. **فصل التكلفة الإضافية (`Landed Cost`) عن الوعاء الضريبي في مرتجعات المشتريات (`app/returns_store.py`)**: يقتصر الإشعار المدين وعكس ضريبة المدخلات على الوعاء الضريبي للفاتورة، بينما يُعكس المخزون و`ItemCosts` بالتكلفة الرأسمالية الفعلية (`taxable + allocated_landed_cost`) ويُقفل فرق التكلفة الإضافية غير المستردة في حساب تكلفة المبيعات/فروقات التكلفة.
  4. **توسيع تغطية المتصفح الفعلي إلى جميع الشاشات الـ46**: فحص آلي كامل (`46` شاشة × `5` ثيمات × مقاسين `1440×900` و`390×844` = `460` فحصًا) في Headless Chromium CDP مع الخادم الفعلي FastAPI.
  5. **إنتاج النسخة المستقلة (`Inventory_Archive_Web_v19_0_1_RC2_Standalone.html`)**: ملف HTML واحد مستقل للعمل دون اتصال (حاسبة الضريبة المختلطة، محاكي إهلاك IAS 16، معاينة طباعة 80mm/A4، وبيان واضح للوظائف المعتمدة على الخادم).

## 2. مصفوفة بوابات القبول (تفريق واضح بين البيئات)

| البوابة | البيئة ونوع الفحص | الأمر المُنفَّذ | النتيجة المتوقعة | النتيجة الفعلية |
| :--- | :--- | :--- | :--- | :--- |
| **1. ذرية SQL وحقن الفشل بـ 4 مواضع** | محاكاة اتصال SQL (`FakePyodbcConn` مع `commit/rollback` منفصل) | `unittest tests/test_v1901_rc2_atomicity_and_concurrency.py` (`test_01`) | اتصال واحد، `0` commit عند الفشل، `0.0000` فرق مالي، `1` commit عند النجاح | **نجح (PASS)** |
| **2. حقن الفشل بـ 4 مواضع عبر API** | اختبار سلوكي على `DemoDataStore` عبر FastAPI `TestClient` | `unittest tests/test_v1901_rc2_atomicity_and_concurrency.py` (`test_02`) | تراجع ذري كامل عند حقن فشل القيد أو التكلفة أو التدقيق | **نجح (PASS)** |
| **3. التزامن (`Barrier(2)`) للعكس والاعتماد** | اختبار تزامن فعلي بمسارين متوازيين على `DemoDataStore` | `unittest tests/test_v1901_rc2_atomicity_and_concurrency.py` (`test_03`) | أثر مالي واحد فقط + رفض الطلب الثاني + ثبات الأثر عند الإعادة | **نجح (PASS)** |
| **4. دورة الأيام الخمسة للأعمار (عميل + مورد)** | اختبار سلوكي بـ `Decimal` عبر API على `DemoDataStore` | `test_v1901_remediation.py` + `test_04` | `2760 ← 1840 ← 1440 ← 1840 ← 2760` وإعادة قراءة التواريخ السابقة | **نجح (PASS)** |
| **5. الضريبة المختلطة `215` + التكلفة الإضافية** | اختبار سلوكي بـ `Decimal` عبر API على `DemoDataStore` | `test_05` | إجمالي `215`، عكس سطري منفرد متطابق مع الأستاذ، وفصل الشحن عن الضريبة | **نجح (PASS)** |
| **6. مجموعة الانحدار الكاملة** | `DemoDataStore` على نسخة مستخرجة نظيفة من `RC2 ZIP` | `python3 -W error::ResourceWarning -m unittest discover -s tests -v` | نجاح كامل بدون أخطاء أو تحذيرات موارد | **نجح (PASS — انظر السجل الخارجي)** |
| **7. فحص الصياغة وعقد POS** | فحص ثابت + اختبار سلوكي JS لـ POS | `py_compile` + `node --check` + `node acceptance/pos_contract.cjs` | `0` أخطاء صياغة + نجاح سعر `137.2500` وحماية السلة | **نجح (PASS)** |
| **8. تغطية جميع الشاشات الـ46 بالمتصفح** | Headless Chromium CDP + خادم FastAPI الفعلي | `acceptance/CHROMIUM_FULL_MATRIX_RC2.txt` | `460/460` فحصًا (`46×5×2`) بـ `0px` تمرير أفقي و`0` أخطاء JS/API | **نجح (PASS — 460/460)** |
| **9. معاينة طباعة 80mm وA4 (PDF)** | Chromium `Page.printToPDF` (معاينة PDF وليست طابعة مادية) | `Page.printToPDF` (`3.15in` و`A4`) | توليد PDF سليم بدون قصّ أو بتر للإجماليات | **نجح (معاينة PDF فقط)** |
| **10. مختبر SQL Server 2014 الفعلي (توافق 120)** | Windows + SQL Server 2014 + `pyodbc` | `acceptance\run_sqlserver2014_lab.ps1` | تثبيت فارغ + ترقية + إعادة ترقية + فحص `024_v1901_Patch.sql` + استعادة | **معلّق (PENDING — مختبر Windows)** |
| **11. الطباعة المادية الفعلية 80mm / A4** | طابعة حرارية 80mm وطابعة A4 في Windows | طباعة إيصال ضريبي مختلط وإشعار مرتجع | عدم بتر الأعمدة أو الأرقام أو التذييل على الورق الفعلي | **معلّق (PENDING — مختبر Windows)** |

## 3. استعلامات المطابقة المالية (SQL Server 2014)
```sql
-- 1. التحقق من توازن جميع قيود الأستاذ العام (الفرق يجب أن يساوي 0.0000)
SELECT h.JournalId, h.JournalNo, h.Status,
       SUM(l.DebitBase) AS TotalDr, SUM(l.CreditBase) AS TotalCr,
       SUM(l.DebitBase) - SUM(l.CreditBase) AS Diff
FROM dbo.JournalHeaders h
INNER JOIN dbo.JournalLines l ON l.JournalId = h.JournalId
WHERE h.Status IN (N'POSTED', N'REVERSED')
GROUP BY h.JournalId, h.JournalNo, h.Status
HAVING ABS(SUM(l.DebitBase) - SUM(l.CreditBase)) > 0.0001;

-- 2. التحقق من عدم وجود مرتجعات معكوسة دون قيد عكسي أو حركة مخزون عكسية
SELECT ReturnId, ReturnNo, Status, ReversalJournalId, ReversalStockTransId
FROM dbo.SalesReturns
WHERE Status = N'REVERSED' AND (ReversalJournalId IS NULL OR ReversalStockTransId IS NULL);

-- 3. التحقق من سجل الترقيات (001-024) ومستوى التوافق 120
SELECT @@VERSION AS SqlVersion, DB_NAME() AS DbName, compatibility_level
FROM sys.databases WHERE name = DB_NAME();
SELECT ScriptName, AppliedAt FROM dbo.SchemaMigrations ORDER BY ScriptName;
```

## 4. دليل اختبار الطباعة المادية والترقية والاستعادة
* **الترقية الآمنة**: خذ نسخة احتياطية كاملة لقاعدة `LocalInventoryDB` والمرفقات، فك `Inventory_Archive_Web_v19_0_1_RC2.zip`، ثم نفّذ `python -m app.db_bootstrap --upgrade` مرتين للتحقق من التكرار الآمن (Idempotency) دون تعديل البيانات التاريخية، وراجع `GET /api/assets/residual-rounding`.
* **الاستعادة**: اختبر `RESTORE DATABASE LocalInventoryDB_Lab FROM DISK = ... WITH MOVE ...` في قاعدة مختبر منفصلة وطابق أعداد الفواتير والمرتجعات وأرصدة الذمم.
* **اختبار الطباعة المادية**: اطبع من شاشة `QuickPOS` على طابعة `80mm` فاتورة مختلطة (`100` خاضع `15%` + `100` معفى = `215.0000`) مع «الرقم المميز»، واطبع فاتورة وإشعار مرتجع على `A4` وتحقق من اكتمال الأعمدة والتذييل.
