from decimal import Decimal

# Conservative explicit sales allowlist; other CFOPs require fiscal review.
SALE_CFOPS=frozenset("""5101 5102 5103 5104 5105 5106 5109 5110 5111 5112 5113 5114 5115 5116 5117 5118 5119 5120 5122 5123 5124 5125 5401 5402 5403 5405 5651 5652 5654 5655 5656 6101 6102 6103 6104 6105 6106 6107 6108 6109 6110 6111 6112 6113 6114 6115 6116 6117 6118 6119 6120 6122 6123 6401 6402 6403 6404 6651 6652 6654 6655 6656 7101 7102 7105 7106 7127 7651 7654""".split()) - {'5124','5125','5116','5117','6116','6117'}

def sales_amount(inf):
    if inf.findtext('./{*}ide/{*}finNFe')!='1' or inf.findtext('./{*}ide/{*}tpNF')!='1':
        return Decimal(0)
    total=Decimal(0)
    for prod in inf.findall('./{*}det/{*}prod'):
        if prod.findtext('{*}CFOP') not in SALE_CFOPS or prod.findtext('{*}indTot')=='0': continue
        total+=Decimal(prod.findtext('{*}vProd') or '0')-Decimal(prod.findtext('{*}vDesc') or '0')
    return total

