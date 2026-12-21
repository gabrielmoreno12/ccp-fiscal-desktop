"""RC acceptance checks. Execute only as a standalone worker in a disposable profile."""
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json
import os
import sys

from updater import APP_TAG

OUTPUT = 'homologacao.jsonl'
A, B, PERIOD = '00000000001082', '00000000001163', '11/2026'
MANUAL = (
    'Conferir os valores de referência e as exceções fiscais com o responsável do escritório.',
    'Validar o certificado, o perfil e a extensão no computador de trabalho.',
    'Conferir pastas, permissões, aparência e recuperação de uma cópia de teste no escritório.',
    'Revisar as evidências da instalação e do reinício da versão candidata no Windows.',
)


class CheckFailed(Exception):
    """Only developer-defined messages may be exported."""


def require(ok, message):
    if not ok:
        raise CheckFailed(message)


def rejects(call, error=ValueError):
    try:
        call()
    except error:
        return
    raise CheckFailed('Uma entrada incompatível foi aceita.')


def das(base):
    from das_tax import calculate, calculate_commerce
    require(calculate(57250,37250,2026)['total']==Decimal('3435.01'), 'Revisar arredondamento do Anexo III.')
    retained = calculate(10000,100000,2026,iss_retained=True)
    require(retained['total']==399 and retained['amounts']['ISS']==0, 'Verificar segregação com retenção.')
    require(calculate_commerce(10000,100000,2026)['total']==400, 'Revisar referência do Anexo I.')
    require(calculate(0,0,2026)['total']==0, 'Erro no cenário sem movimento.')
    rejects(lambda:calculate(100,-1,2026))
    from exercises import approved_period
    rejects(lambda:calculate(100,100,2027))
    require(not approved_period('01/2027'),'Exercício ainda não homologado liberado.')
    rejects(lambda:calculate(100,100,2099))
    return 'Anexos I e III, retenção, arredondamento, valor zero e período sem tabela.'


def nfse(base):
    from report import build_report
    from safety import fiscal_status
    def note(i, **changes):
        data=dict(key=str(i),issuer=A,number=str(i),company='Fictícia',date='2026-11-01',
                  replaces='',desc='Serviço',status='100',amount=Decimal('25.01'))
        data.update(changes)
        return data
    notes=[note(1),note(2),note(3),note(4,desc='Devolução'),note(5,desc='Estorno'),
           note(6,issuer=B),note(7,date='2026-12-01'),note(8,replaces='3')]
    result=build_report({n['key']:n for n in notes},{'2':{'CANCELADA'}},A,2026,11,True,0,0)
    require(result['totals']['NORMAL']==Decimal('50.02') and len(result['rows'])==6 and
            all(result['counts'][s]==1 for s in ('SUBSTITUIDA','CANCELADA','DEVOLUCAO','ESTORNO')),
            'O filtro por emitente, competência ou situação divergiu.')
    complete=build_report({}, {}, A,2026,11,True,0,0)
    partial=build_report({}, {}, A,2026,11,True,1,0)
    require(fiscal_status(complete)=='Sem notas localizadas' and not partial['complete'],
            'Consulta parcial confundida com ausência de movimento.')
    return '8 notas fictícias, 2 normais com total de 50,02. Consulta incompleta diferenciada de lista vazia.'


def sat(base):
    from sat_fiscal import sales_amount
    from defusedxml.ElementTree import fromstring
    xml=('<infNFe><ide><finNFe>1</finNFe><tpNF>1</tpNF></ide>'
         '<det><prod><CFOP>6108</CFOP><vProd>100</vProd><vDesc>10</vDesc></prod></det>'
         '<det><prod><CFOP>5915</CFOP><vProd>200</vProd></prod></det></infNFe>')
    for variant,amount in [(xml,90),(xml.replace('<tpNF>1','<tpNF>0'),0),
                           (xml.replace('<finNFe>1','<finNFe>4'),0)]:
        require(sales_amount(fromstring(variant))==amount,'Revisar venda líquida e exclusões por operação.')
    return 'Venda líquida de 90,00. Entrada, devolução e remessa excluídas.'


def batches(base):
    from batch import Control, execute
    for size in (10,100,500):
        keys=list(range(size))
        control=Control()
        seen=[]
        def run(cfg, *_):
            i=cfg['cnpj']
            seen.append(i)
            if i==2:
                raise OSError()
            if i==size-3:
                control.cancel()
            return dict(complete=i!=1,rows=[],counts={})
        pending=execute({},keys,control,lambda event:None,run)
        require(seen==keys[:-2] and pending==[1,2,*keys[-2:]], 'Interrupção perdeu ou repetiu empresas.')
        retried=[]
        def resume(cfg,*_):
            retried.append(cfg['cnpj'])
            return dict(complete=True,rows=[],counts={})
        require(not execute({},pending,Control(),lambda event:None,resume) and retried==pending,
                'Retomada incorreta das pendências.')
    return '10, 100 e 500 empresas. Em cada lote, uma parcial, uma falha e duas canceladas retomadas.'


def checkpoints(base):
    import invoice_queue as q
    cfg=dict(month='11',year='2026',env='Testes',format='CONSULTA')
    state=q.plan(cfg,[A,B],'Exemplo')
    response=dict(cnpj=A,month=11,year=2026,env='Testes',complete=True,download=False)
    q.complete(base,state,A,response)
    rejects(lambda:q.complete(base,state,A,response))
    rejects(lambda:q.complete(base,state,'fora',dict(response,cnpj='fora')))
    rejects(lambda:q.complete(base,state,B,dict(response,cnpj=B,month=12)))
    require(q.check(q.read(base),cfg,'Exemplo')==[B],'A fila não preservou a única empresa pendente.')
    return 'Retomada após releitura. Repetição, empresa alheia ao lote e mês incorreto recusados.'


def bridge(base):
    import bridge_job as jobs
    import bridge_monitor as journal
    import bridge_control
    import lot_store
    from time import time
    require(bridge_control.root().parent==base, 'Perfil temporário inválido.')
    job=dict(id='a'*32,cnpj=A,period=PERIOD,mode='pgdas-v2',expires=time()+60,das='60.00',fingerprint='b'*64)
    lot_store.create([((A,PERIOD),job['fingerprint'])],base)
    lot_store.claim(job)
    bridge_control.write(bridge_control.root()/'job.json',job)
    token=job['id']
    require(jobs.progress(token,'summary','60.01') and not jobs.reserve(token,'60.00'),
            'Divergência de um centavo não bloqueada.')
    require(jobs.progress(token,'summary','60.00') and jobs.reserve(token,'60.00'),
            'Não foi possível reservar a tentativa simulada.')
    jobs.progress(token,'summary','60.00')
    require(not jobs.reserve(token,'60.00'),'Tentativa repetida aceita.')
    receipt,guide=base/'recibo.pdf',base/'guia.pdf'
    receipt.write_bytes(b'%PDF-1.4 simulated receipt')
    journal.record_document(job,'receipt',receipt)
    require(not jobs.progress(token,'complete') and lot_store.reconcile()[0]['phase']=='review',
            'Lote concluído sem guia.')
    guide.write_bytes(b'%PDF-1.4 simulated guide')
    journal.record_document(job,'guide',guide)
    require(jobs.progress(token,'complete') and not lot_store.reconcile(),'Par não reconciliado.')
    jobs.cancel()
    require(jobs.lock_path(job).is_file(),'Bloqueio de repetição perdido.')
    return 'Diferença de 0,01 bloqueada. Uma reserva, recibo antes da guia e retomada sem duplicar.'


def backup(base):
    import fiscal_backup as copies
    import registry
    from bridge_control import write
    file=base/'empresas.json'
    registry.save(file,[registry.entry('01','Exemplo',A)])
    write(base/'configuracoes.json',dict(env='Testes',password='SENTINELA',cert='SENTINELA'))
    snapshot=copies.snapshot(base)
    require(b'SENTINELA' not in (snapshot/'configuracoes.json').read_bytes(),'Campo privado incluído.')
    file.write_bytes(b'{')
    copies.restore(base,snapshot,file.name)
    require(registry.load(file)[0]['cnpj']==A,'Falha ao recuperar cadastro.')
    (snapshot/file.name).write_bytes(b'[]')
    rejects(lambda:copies.restore(base,snapshot,file.name))
    require(registry.load(file)[0]['cnpj']==A,'Cadastro sobrescrito por cópia danificada.')
    return 'Cadastro recuperado. Cópia alterada recusada e credenciais fictícias excluídas.'


def documents(base):
    from safety import atomic_document
    from document_library import load, filtered, spreadsheet
    from bridge_monitor import record_documents
    from archive_checks import accessible
    receipt,guide=base/'receipt.pdf',base/'guide.pdf'
    atomic_document(receipt,b'%PDF-receipt')
    atomic_document(guide,b'%PDF-guide')
    rejects(lambda:atomic_document(receipt,b'errado'),OSError)
    job=dict(id='x',cnpj=A,period=PERIOD,das='12.00',companyName='=Exemplo')
    record_documents(job,dict(receipt=receipt,guide=guide))
    rows=filtered(load(),'exemplo')
    require(len(rows)==1 and rows[0].complete and "'=Exemplo" in spreadsheet(rows),'Revisar histórico e exportação.')
    guide.write_bytes(b'not a PDF')
    require(not accessible(guide,header=True),'Guia inválida aceita.')
    return 'PDF preservado, cabeçalho inválido recusado e fórmula de planilha neutralizada.'


def monthly(base):
    import closing_month
    import registry
    import bridge_monitor
    path=base/'empresas.json'
    registry.save(path,[registry.entry('1','Exemplo',A),registry.entry('2','Sem vínculo')])
    bridge_monitor.audit_row(A+'|'+PERIOD,'Exemplo','60','Divergência',revenue='1000',declared='61')
    rows=closing_month.load_month(path,PERIOD)
    issues=closing_month.load_month(path,PERIOD,review=True)
    require(len(rows)==2 and any(row[4]=='Divergência' for row in rows) and
            any(issue.category=='Cadastro' for issue in issues),'Revisar consolidação e alertas de cadastro.')
    return 'Duas empresas no fechamento, divergência e cadastro sem CNPJ identificados.'


def volume(base):
    from document_library import Package, filtered, summary
    rows=[Package(str(i),'Fictícia '+str(i),f'{i:014d}',PERIOD,Decimal('1.01'),0,
                  (None,None),('Sem registro','Sem registro'),i%2==1) for i in range(20000)]
    visible=filtered(rows,'ficticia',PERIOD,'missing')
    require(len(visible)==10000 and '10.100,00' in summary(rows) and
            len(filtered(rows,'ficticia 19999',history=True))==1,'Revisar busca e totais do histórico.')
    return '20 mil registros fictícios em memória. Filtro e total de 10 mil versões atuais conferidos.'


def updates(base):
    from updater import _check_url, INSTALLER, REPO, release_key
    url=f'https://github.com/{REPO}/releases/download/{APP_TAG}/{INSTALLER}'
    _check_url(url,APP_TAG,INSTALLER)
    rejects(lambda:_check_url(url+'?outro',APP_TAG,INSTALLER))
    rejects(lambda:_check_url(url,'v0.01',INSTALLER))
    require(release_key(APP_TAG)>release_key('v0.42-beta.1'),'Ordem de versão incorreta.')
    return 'Canal e versão conferidos localmente. Endereços divergentes recusados.'


CHECKS = (
    ('Conferência de DAS',das),('NFS-e Nacional',nfse),('NF-C SAT SEF',sat),
    ('Consulta em lote',batches),('Recuperação da fila',checkpoints),
    ('PGDAS-D e Bridge',bridge),('Documentos e relatórios',documents),
    ('Fechamento e cadastro',monthly),('Backups e privacidade',backup),
    ('Desempenho da pesquisa',volume),('Atualizador',updates),
)


def run_case(fn, base):
    start=perf_counter()
    try:
        evidence=fn(base)
        ok=True
    except CheckFailed as exc:
        ok,evidence=False,str(exc)
    except Exception as exc:
        ok,evidence=False,'Falha técnica ('+type(exc).__name__+'). Repita o teste e consulte o diagnóstico.'
    return dict(ok=ok,evidence=evidence,ms=round((perf_counter()-start)*1000,2))


def block_network(event, args):
    if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):
        raise PermissionError('Homologação sem rede')


def main():
    # Called only in the disposable process, before the application or its timers start.
    sys.addaudithook(block_network)
    os.environ.pop('CCP_READY',None)
    with open(OUTPUT,'x',encoding='utf-8') as stream:
        failed=False
        for name,fn in CHECKS:
            with TemporaryDirectory(prefix='caso-',dir=Path.cwd()) as folder:
                os.environ['LOCALAPPDATA']=folder
                base=Path(folder)/'CCP-NFSe'
                base.mkdir()
                result=run_case(fn,base)
            failed |= not result['ok']
            print(json.dumps(dict(version=APP_TAG,module=name,**result),ensure_ascii=False),file=stream,flush=True)
    return int(failed)


if __name__=='__main__':
    sys.exit(main())
