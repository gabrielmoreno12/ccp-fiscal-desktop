"""Independent 2026 Annex III calculation; no approval of unsupported cases."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from exercises import rules_for
D = Decimal
CENT = D("0.01")
RULE_VERSION = "2026.1"
SOURCE = "LC 123/2006, Anexo III; Resolução CGSN 140/2018"
RULES = (
    (180000,"0.06",0,("4","3.5","12.82","2.78","43.4","33.5")),
    (360000,"0.112",9360,("4","3.5","14.05","3.05","43.4","32")),
    (720000,"0.135",17640,("4","3.5","13.64","2.96","43.4","32.5")),
    (1800000,"0.16",35640,("4","3.5","13.64","2.96","43.4","32.5")),
    (3600000,"0.21",125640,("4","3.5","12.82","2.78","43.4","33.5")),
    (4800000,"0.33",648000,("35","15","16.03","3.47","30.5","0")),
)
TAXES = ("IRPJ","CSLL","COFINS","PIS","CPP","ISS")

def calculate(revenue, rbt12, year, *, iss_outside=False, iss_retained=False):
    if rules_for(year) != RULE_VERSION:
        raise ValueError("Competência sem tabela validada")
    revenue, rbt12 = D(str(revenue)), D(str(rbt12))
    if not revenue.is_finite() or not rbt12.is_finite() or revenue < 0 or rbt12 < 0:
        raise ValueError("Receita inválida")
    if rbt12 > 4800000:
        raise ValueError("Limite excedido")
    with localcontext() as ctx:
        ctx.prec = 40
        for index,(limit,nominal,deduction,shares) in enumerate(RULES,1):
            if rbt12 <= limit:
                break
        effective = (rbt12*D(nominal)-D(deduction))/rbt12 if rbt12 else D("0.06")
        rates = [effective*D(s)/100 for s in shares]
        if index == 6 and not iss_outside:
            raise ValueError("Confirmar ISS fora do DAS e sublimite")
        if index < 6 and iss_outside:
            raise ValueError("Sublimite exige revisão manual")
        if index == 5 and rates[-1] > D("0.05"):
            excess = rates[-1]-D("0.05")
            for i in range(5):
                rates[i] += excess*D(shares[i])/D("66.5")
            rates[-1] = D("0.05")
        if iss_retained:
            rates[-1] = D(0)
        amounts = {name:(revenue*rate).quantize(CENT,rounding=ROUND_HALF_UP) for name,rate in zip(TAXES,rates)}
        return {"band":index,"effective":effective,"amounts":amounts,"total":sum(amounts.values(),D(0))}

COMMERCE_RULES = (
 (180000,"0.04",0,("5.5","3.5","12.74","2.76","41.5","34")),
 (360000,"0.073",5940,("5.5","3.5","12.74","2.76","41.5","34")),
 (720000,"0.095",13860,("5.5","3.5","12.74","2.76","42","33.5")),
 (1800000,"0.107",22500,("5.5","3.5","12.74","2.76","42","33.5")),
 (3600000,"0.143",87300,("5.5","3.5","12.74","2.76","42","33.5")),
)
COMMERCE_TAXES=("IRPJ","CSLL","COFINS","PIS","CPP","ICMS")

def calculate_commerce(revenue,rbt12,year,*,icms_st=False,monophase=False):
    revenue,rbt12=D(str(revenue)),D(str(rbt12))
    if rules_for(year)!=RULE_VERSION or not revenue.is_finite() or not rbt12.is_finite() or min(revenue,rbt12)<0 or rbt12>3600000:
        raise ValueError("Comércio: competência, receita ou sublimite fora do escopo")
    with localcontext() as ctx:
        ctx.prec=40
        for band,(limit,nominal,deduction,shares) in enumerate(COMMERCE_RULES,1):
            if rbt12<=limit:break
        effective=(rbt12*D(nominal)-D(deduction))/rbt12 if rbt12 else D("0.04")
        excluded=set()
        if icms_st:excluded.add("ICMS")
        if monophase:excluded.update(("PIS","COFINS"))
        amounts={k:D("0.00") if k in excluded else (revenue*effective*D(v)/100).quantize(CENT,rounding=ROUND_HALF_UP) for k,v in zip(COMMERCE_TAXES,shares)}
        return dict(band=band,effective=effective,amounts=amounts,total=sum(amounts.values()))


def check_iss_distribution(revenue, rbt12, proposed):
    """Cross-check Annex III before automatic submission, without changing the proposal."""
    if not rbt12.is_finite() or not 0 <= rbt12 <= 3600000:
        raise ValueError("RBT12 fora do escopo de envio automático")
    if rbt12 <= 1800000:
        return
    # LC 123, Anexo III, nota da 5ª faixa. Published percentages for the
    # federal portion can differ from normalizing the original shares.
    with localcontext() as ctx:
        ctx.prec = 40
        effective = (rbt12 * D(RULES[4][1]) - RULES[4][2]) / rbt12
        if effective <= D("0.1492537"):
            return
        federal = (effective - D("0.05")) * revenue
        amounts = [(federal * D(p) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
                   for p in ("6.02", "5.26", "19.28", "4.18", "65.26")]
        amounts.append((revenue * D("0.05")).quantize(CENT, rounding=ROUND_HALF_UP))
        if proposed != dict(zip(TAXES, amounts)):
            raise ValueError("Revisão manual da partilha na 5ª faixa com ISS limitado a 5%")
