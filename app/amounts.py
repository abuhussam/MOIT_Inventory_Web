"""Normalize financial inputs to the scale actually persisted."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext


def decimal_value(value):
    try:
        n = Decimal(str(value))
    except (ValueError, InvalidOperation):
        raise ValueError("القيمة الرقمية غير صالحة.") from None
    if not n.is_finite():
        raise ValueError("القيمة الرقمية غير محدودة.")
    return n


def quant(value, scale=4):
    with localcontext() as ctx:
        ctx.prec = 48
        n = decimal_value(value)
        if abs(n) >= Decimal(10) ** (18-scale):
            raise ValueError("القيمة تتجاوز سعة الحقل في قاعدة البيانات.")
        result = n.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)
        if abs(result) >= Decimal(10) ** (18-scale):
            raise ValueError("القيمة بعد التقريب تتجاوز سعة الحقل.")
        return result


def legacy_exact_number(value, scale=4):
    """Keep numeric API compatibility; refuse precision loss at the float boundary."""
    exact = quant(value, scale)
    number = float(exact)
    if Decimal(str(number)) != exact:
        raise ValueError("القيمة لا يمكن تمثيلها بدقة في الواجهة الرقمية الحالية.")
    return number


def legacy_input_number(value):
    """Reject precision lost by coercion, before Pydantic/legacy float conversion.

    Does not quantize: the existing business rules still choose the field scale.
    JSON numbers already parsed as float cannot recover their original lexeme.
    """
    exact = decimal_value(value)
    number = float(exact)
    if not Decimal(str(number)).is_finite() or Decimal(str(number)) != exact:
        raise ValueError("القيمة لا يمكن تمثيلها بدقة في الواجهة الرقمية الحالية.")
    return number


def invoice_unit_price(value):
    exact = decimal_value(value)
    if exact < 0:
        raise ValueError("سعر الوحدة لا يمكن أن يكون سالباً.")
    return legacy_exact_number(exact)


def add_amount(a, b, scale=4):
    """Sum persisted-scale amounts without binary floating point arithmetic."""
    return legacy_exact_number(decimal_value(a) + decimal_value(b), scale)


def subtract_amount(a, b, scale=4):
    return legacy_exact_number(decimal_value(a) - decimal_value(b), scale)


def exact_stock_input(value, *, nonnegative=False):
    """For stock columns persisted at three decimals, never silently round."""
    exact = decimal_value(value)
    if quant(exact, 3) != exact or (nonnegative and exact < 0):
        raise ValueError("كمية المخزون غير صالحة أو تتجاوز ثلاث خانات عشرية.")
    return legacy_exact_number(exact, 3)


def nonnegative_amount(value, scale=4):
    exact = decimal_value(value)
    if exact < 0:
        raise ValueError("المبلغ لا يمكن أن يكون سالباً.")
    return legacy_exact_number(exact, scale)


def positive_amount(value, scale=4):
    """Validate the original value and enforce the existing persisted scale."""
    exact = decimal_value(value)
    if exact <= 0:
        raise ValueError("المبلغ أو الكمية يجب أن تكون أكبر من صفر.")
    result = legacy_exact_number(exact, scale)
    if result <= 0:
        raise ValueError("المبلغ أو الكمية يساوي صفراً بعد التقريب.")
    return result


def remaining_return_amounts(original_tax, original_vat, posted_tax, posted_vat):
    """Use actual posted snapshots, not estimated prior proportional amounts."""
    tax = quant(decimal_value(original_tax) - decimal_value(posted_tax))
    vat = quant(decimal_value(original_vat) - decimal_value(posted_vat))
    if tax < 0 or vat < 0:
        raise ValueError("مبالغ المرتجعات السابقة تتجاوز الأصل؛ يلزم تدقيق المستند.")
    return tax, vat, quant(tax + vat)


def product(a, b, scale=4):
    return legacy_exact_number(decimal_value(a) * decimal_value(b), scale)


def stock_quantity(value):
    result = quant(value, 3)
    if result <= 0 or result != decimal_value(value):
        raise ValueError("كمية المخزون يجب أن تكون موجبة وبدقة ثلاث خانات كحد أقصى.")
    return legacy_exact_number(result, 3)


def allocate_amount(total, weights):
    """Allocate at persisted precision. Cumulative rounding preserves the total."""
    weights = [decimal_value(w) for w in weights]
    denominator = sum(weights)
    if not denominator:
        weights = [Decimal(1)] * len(weights)
        denominator = len(weights)
    previous = cumulative = Decimal(0)
    total = quant(total)
    for weight in weights:
        cumulative += weight
        target = quant(total * cumulative / denominator)
        yield legacy_exact_number(target - previous)
        previous = target
