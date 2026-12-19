from contextlib import ExitStack
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.urls import reverse
from apps.empresas.models import (Empresa, EmpresaUsuario, CadastroOmie, ContaPagarOmie,
    MovimentoFinanceiroOmie, NotificacaoSistema, LeituraNotificacao, ProjetoOmie,
    DepartamentoOmie, CategoriaOmie, AmbienteWhiteLabel)
from apps.compras.models import BudgetConfiguracaoCompra, BudgetLimiteCompra
from .budget_financeiro_services import detalhes_gastos_financeiros
from .budget_services import budget_compras
from .budget_views import token_detalhes
from .budget_notifications import verificar_budget_financeiro, notificacoes_visiveis


class BudgetInteractionsTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username='budget-viewer')
        self.outro = get_user_model().objects.create_user(username='budget-other')
        self.empresa = Empresa.objects.create(nome='Budget A', nome_fantasia='Empresa A', cnpj='11111111000111', grupo='Budget')
        self.empresa_b = Empresa.objects.create(nome='Budget B', nome_fantasia='Empresa B', cnpj='22222222000122', grupo='Budget')
        for user in (self.usuario, self.outro):
            EmpresaUsuario.objects.create(empresa=self.empresa, usuario=user, papel=EmpresaUsuario.Papel.VISUALIZADOR,
                areas_permitidas=['financeiro'], dashboards_permitidos=['financeiro:budget'])
        self.config = BudgetConfiguracaoCompra.objects.create(empresa=self.empresa, tipos_controle=['projeto','departamento','categoria'])
        for tipo, codigo in [('projeto','11'),('departamento','D1'),('categoria','2.01')]:
            BudgetLimiteCompra.objects.create(empresa=self.empresa, configuracao=self.config, tipo_controle=tipo,
                referencia_codigo=codigo, referencia_nome=tipo+' A', limite_compra=1000)
        ProjetoOmie.objects.create(empresa=self.empresa,codigo=11,nome='Projeto A')
        DepartamentoOmie.objects.create(empresa=self.empresa,codigo='D1',descricao='Depto A')
        CategoriaOmie.objects.create(empresa=self.empresa,codigo='2.01',descricao='Categoria A',conta_despesa=True)
        self.fornecedor = CadastroOmie.objects.create(empresa=self.empresa, codigo_cliente_omie=90, razao_social='Fornecedor <Especial>')
        self.client.force_login(self.usuario)
        self.url = reverse('dashboards:dashboard',args=[self.empresa.slug,'financeiro','budget'])
        self.detalhes = reverse('dashboards:budget_detalhes',args=[self.empresa.slug])
        self.listar = reverse('empresas:notificacoes',args=[self.empresa.slug])
        self.ler = reverse('empresas:notificacoes_lidas',args=[self.empresa.slug])
        patcher = patch('apps.dashboards.budget_notifications.timezone.localdate', return_value=date(2026,2,20))
        patcher.start();self.addCleanup(patcher.stop)

    def conta(self, codigo=1, pago=800, **kwargs):
        values = dict(empresa=self.empresa, codigo_lancamento_omie=codigo, codigo_projeto=11,
            codigo_categoria='2.01', fornecedor=self.fornecedor, numero_documento_fiscal='NF-'+str(codigo),
            data_previsao=date(2026,2,10), valor_documento=1000, distribuicao=[{'cCodDep':'D1','nPerDep':100}])
        values.update(kwargs)
        conta = ContaPagarOmie.objects.create(**values)
        if pago is not None:
            MovimentoFinanceiroOmie.objects.create(empresa=conta.empresa, codigo_titulo=codigo,
                natureza='P', valor_pago=pago, data_pagamento=date(2026,3,10))
        return conta

    def dados(self,dimensao='projeto',**filters):
        return budget_compras(self.empresa,'mes-2026-02','','',[self.empresa.pk],dimensao,area_slug='financeiro',**filters)

    def token(self,dimensao='projeto',**filters):
        return token_detalhes(self.usuario,self.empresa,self.dados(dimensao,**filters),[self.empresa.pk],
            filters.get('projetos'),filters.get('departamentos'),filters.get('categorias'))

    def test_modal_total_equals_ranking_with_partial_payments_and_rateios(self):
        self.conta(pago=200,categorias=[{'codigo_categoria':'2.01','percentual':40},{'codigo_categoria':'2.02','percentual':60}],
                   distribuicao=[{'cCodDep':'D1','nPerDep':25},{'cCodDep':'D2','nPerDep':75}])
        for dim,code,filters in [('projeto','11',{}),('departamento','D1',{}),('categoria','2.01',{}),
                                 ('categoria','2.01',{'departamentos':[f'{self.empresa.pk}:D1']})]:
            with self.subTest(dim=dim,filters=filters):
                dados = self.dados(dim,**filters)
                response = self.client.get(self.detalhes,{'token':self.token(dim,**filters),'empresa':self.empresa.pk,'codigo':code})
                self.assertEqual(response.status_code,200)
                json = response.json()
                self.assertEqual(Decimal(json['total']),dados['total_gasto'])
                self.assertEqual(json['linhas'][0]['fornecedor'],'Fornecedor <Especial>')
                self.assertEqual(json['linhas'][0]['nf'],'NF-1')
                self.assertEqual(json['linhas'][0]['data'],'10/02/2026')
                self.assertEqual(json['linhas'][0]['data_pagamento'],'10/03/2026')

    def test_unpaid_cancelled_hidden_and_foreign_accounts_do_not_enter_details(self):
        self.conta(codigo=1,pago=None)
        self.conta(codigo=2,status_titulo='CANCELADO')
        self.conta(codigo=3,data_previsao=None)
        self.conta(codigo=4,empresa=self.empresa_b,fornecedor=None)
        data=detalhes_gastos_financeiros(date(2026,2,1),date(2026,2,28),self.empresa.pk,'projeto','11')
        self.assertEqual(data['quantidade'],0)
        self.assertEqual(Decimal(data['total']),0)

    def test_details_pagination_does_not_duplicate_payments(self):
        self.conta(codigo=1,pago=20);self.conta(codigo=2,pago=30);self.conta(codigo=3,pago=40)
        pages=[detalhes_gastos_financeiros(date(2026,2,1),date(2026,2,28),self.empresa.pk,'projeto','11',pagina=p,tamanho=2) for p in (1,2)]
        self.assertEqual([i['codigo'] for d in pages for i in d['linhas']],[1,2,3])
        self.assertEqual([Decimal(d['total']) for d in pages],[90,90])
        self.assertTrue(pages[0]['tem_proxima']);self.assertFalse(pages[1]['tem_proxima'])

    def test_signed_details_reject_tampering_other_user_or_company_and_expiry(self):
        token=self.token()
        for params in ({'token':token+'x','empresa':self.empresa.pk}, {'token':token,'empresa':self.empresa_b.pk}):
            self.assertIn(self.client.get(self.detalhes,{**params,'codigo':'11'}).status_code,(400,404))
        self.client.force_login(self.outro)
        self.assertEqual(self.client.get(self.detalhes,{'token':token,'empresa':self.empresa.pk,'codigo':'11'}).status_code,404)
        with patch('django.core.signing.time.time',return_value=0):
            expirado=self.token()
        self.assertEqual(self.client.get(self.detalhes,{'token':expirado,'empresa':self.empresa.pk,'codigo':'11'}).status_code,400)


    def test_revoked_dashboard_access_blocks_details_and_notifications(self):
        self.conta();verificar_budget_financeiro(self.empresa);token=self.token()
        EmpresaUsuario.objects.filter(usuario=self.usuario).update(dashboards_permitidos=['financeiro:contas-a-pagar'])
        self.assertEqual(self.client.get(self.detalhes,{'token':token,'empresa':self.empresa.pk,'codigo':'11'}).status_code,404)
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],0)

    def test_eighty_and_over_hundred_for_items_and_totals_are_idempotent(self):
        self.conta(pago=799.99);verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.count(),0)
        MovimentoFinanceiroOmie.objects.update(valor_pago=800);verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.filter(limiar=80).count(),6)
        verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.count(),6)
        MovimentoFinanceiroOmie.objects.update(valor_pago=1000);verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.filter(limiar=100).count(),6)
        self.assertEqual(self.dados()['itens_estourados'],1)
        MovimentoFinanceiroOmie.objects.update(valor_pago=1000.01);verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.filter(limiar=100).count(),6)
        self.assertEqual(self.dados()['itens_estourados'],1)
        verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.count(),12)
        self.assertEqual(NotificacaoSistema.objects.filter(total=True).count(),6)

    def test_monthly_alerts_have_distinct_periods_and_zero_budget_never_divides(self):
        self.config.periodicidades_controle={'projeto':'mensal'};self.config.save()
        self.conta();verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.filter(dimensao='projeto',inicio=date(2026,2,1)).count(),2)
        ContaPagarOmie.objects.update(data_previsao=date(2026,3,10))
        with patch('apps.dashboards.budget_notifications.timezone.localdate',return_value=date(2026,3,20)):
            verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.filter(dimensao='projeto',inicio=date(2026,3,1)).count(),2)
        BudgetLimiteCompra.objects.update(limite_compra=0)
        verificar_budget_financeiro(self.empresa)
        self.assertFalse(NotificacaoSistema.objects.filter(limiar=100).exists())

    def test_receipts_are_individual_and_post_only(self):
        self.conta();verificar_budget_financeiro(self.empresa)
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],6)
        self.assertEqual(self.client.get(self.ler).status_code,405)
        self.assertEqual(self.client.post(self.ler).status_code,200)
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],0)
        self.client.force_login(self.outro)
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],6)
        foreign=NotificacaoSistema.objects.create(empresa=self.empresa_b,dimensao='projeto',referencia_codigo='11',
            inicio=date(2026,1,1),fim=date(2026,12,31),limiar=80,titulo='Privado',mensagem='Não pode aparecer')
        self.assertEqual(self.client.post(self.ler,{'id':foreign.pk}).status_code,404)
        self.assertFalse(LeituraNotificacao.objects.filter(notificacao=foreign).exists())
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.outro)
        self.assertEqual(csrf.post(self.ler).status_code,403)

    def test_white_label_filters_notifications_and_details_even_for_superuser(self):
        marca=AmbienteWhiteLabel.objects.create(nome='Marca A',slug='marca-a',dominio='marca-a.example.com',dominio_ativo=True)
        marca.empresas.add(self.empresa_b)
        self.conta();verificar_budget_financeiro(self.empresa);token=self.token()
        admin=get_user_model().objects.create_user(username='root-budget',is_superuser=True,is_staff=True)
        self.client.force_login(admin)
        with self.settings(ALLOWED_HOSTS=['testserver','marca-a.example.com']):
            self.assertEqual(self.client.get(self.listar,HTTP_HOST='marca-a.example.com').status_code,404)
            url_b=reverse('empresas:notificacoes',args=[self.empresa_b.slug])
            self.assertEqual(self.client.get(url_b,HTTP_HOST='marca-a.example.com').json()['nao_lidas'],0)
            self.assertEqual(self.client.get(self.detalhes,{'token':token,'empresa':self.empresa.pk,'codigo':'11'},HTTP_HOST='marca-a.example.com').status_code,404)

    def test_search_renders_items_beyond_the_initial_six_and_links(self):
        for i in range(20,28):
            BudgetLimiteCompra.objects.create(empresa=self.empresa,configuracao=self.config,tipo_controle='projeto',referencia_codigo=str(i),referencia_nome=f'Projeto extra {i}',limite_compra=100)
        response=self.client.get(self.url,{'_filtrar':'1','periodo':'mes-2026-02','budget_dimensao':'projeto'})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'data-budget-search')
        self.assertContains(response,'Projeto extra 27')
        self.assertContains(response,'data-budget-item',count=9)
        self.assertContains(response,'id="budget-details-modal"')
        self.assertContains(response,'budget_financeiro.js')

    def test_budget_view_initializes_events_and_purchase_view_does_not(self):
        self.conta()
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.assertTrue(NotificacaoSistema.objects.exists())
        NotificacaoSistema.objects.all().delete()
        EmpresaUsuario.objects.filter(usuario=self.usuario).update(papel='gestor')
        url=reverse('dashboards:dashboard',args=[self.empresa.slug,'compras','budget'])
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertFalse(NotificacaoSistema.objects.exists())

    def test_budget_config_change_checks_alerts_after_commit(self):
        self.conta(pago=900)
        EmpresaUsuario.objects.filter(usuario=self.usuario).update(papel='gestor')
        url=reverse('dashboards:budget_financeiro',args=[self.empresa.slug])
        with patch('apps.dashboards.budget_notifications.verificar_budget_com_seguranca') as verificar:
            with self.captureOnCommitCallbacks(execute=True):
                response=self.client.post(url,{'acao':'definir_tipos','tipos_controle':['projeto']})
            self.assertEqual(response.status_code,302)
            verificar.assert_called_once()

    def test_event_unique_constraint_prevents_simultaneous_duplicates(self):
        self.conta();verificar_budget_financeiro(self.empresa)
        evento=NotificacaoSistema.objects.first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            NotificacaoSistema.objects.create(empresa=evento.empresa,dimensao=evento.dimensao,
                referencia_codigo=evento.referencia_codigo,total=evento.total,inicio=evento.inicio,
                fim=evento.fim,limiar=evento.limiar,titulo='Duplicado',mensagem='Duplicado')

    def test_financial_sync_checks_alerts_after_commit_only_on_success(self):
        from apps.empresas.models import IntegracaoOmie, SincronizacaoOmie
        from apps.empresas.omie import executar_sincronizacao_omie, OmieAPIError
        integracao=IntegracaoOmie(empresa=self.empresa,app_key='test');integracao.definir_app_secret('test');integracao.save()
        consultas=('clientes','projetos','departamentos','categorias','tipos_conta_corrente','contas_correntes',
                   'contas_pagar','contas_receber','movimentos_financeiros','pesq_titulos_financeiros',
                   'lancamentos_conta_corrente','recebimentos_nfe')
        for falhar in (False,True):
            with self.subTest(falhar=falhar),ExitStack() as stack:
                mocks={nome:stack.enter_context(patch('apps.empresas.omie.consultar_'+nome,return_value={})) for nome in consultas}
                stack.enter_context(patch('apps.empresas.omie._atualizar_resumo_financeiro_empresa',return_value=0))
                stack.enter_context(patch('apps.empresas.omie._atualizar_saldos_extrato_contas_correntes',return_value=0))
                verificar=stack.enter_context(patch('apps.dashboards.budget_notifications.verificar_budget_com_seguranca'))
                if falhar:mocks['contas_pagar'].side_effect=OmieAPIError('Falha real')
                sync=SincronizacaoOmie.objects.create(empresa=self.empresa,recurso='financeiro',periodo='mes_atual')
                with self.captureOnCommitCallbacks(execute=True):
                    executar_sincronizacao_omie(sync.pk)
                sync.refresh_from_db()
                if falhar:
                    self.assertEqual(sync.status,'erro');verificar.assert_not_called()
                else:
                    self.assertEqual(sync.status,'concluida');verificar.assert_called_once()

    def test_in_progress_sync_never_emits_partial_budget_alerts(self):
        from apps.empresas.models import SincronizacaoOmie
        self.conta()
        sync=SincronizacaoOmie.objects.create(empresa=self.empresa,recurso='financeiro',status='em_andamento')
        verificar_budget_financeiro(self.empresa)
        self.assertFalse(NotificacaoSistema.objects.exists())
        sync.status='concluida';sync.save()
        verificar_budget_financeiro(self.empresa)
        self.assertEqual(NotificacaoSistema.objects.count(),6)

    def test_company_bell_is_absent_from_main_menu_and_scoped_inside_company(self):
        self.assertNotContains(self.client.get(reverse('empresas:lista')),'data-system-notifications')
        response=self.client.get(self.url)
        self.assertContains(response,'data-system-notifications')
        self.assertContains(response,self.listar)
        self.assertContains(response,'data-company-name="Empresa A"')
        self.assertEqual(self.client.get('/notificacoes/').status_code,404)

    def test_company_counts_and_read_all_never_touch_another_authorized_company(self):
        EmpresaUsuario.objects.create(empresa=self.empresa_b,usuario=self.usuario,papel='gestor')
        self.conta();verificar_budget_financeiro(self.empresa)
        evento_b=NotificacaoSistema.objects.create(empresa=self.empresa_b,dimensao='projeto',referencia_codigo='11',
            inicio=date(2026,1,1),fim=date(2026,12,31),limiar=100,titulo='Outra empresa',mensagem='Outra empresa')
        url_b=reverse('empresas:notificacoes',args=[self.empresa_b.slug])
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],6)
        self.assertEqual(self.client.get(url_b).json()['nao_lidas'],1)
        self.assertEqual(self.client.post(self.ler,{'id':evento_b.pk}).status_code,404)
        self.assertEqual(self.client.post(self.ler).status_code,200)
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],0)
        self.assertEqual(self.client.get(url_b).json()['nao_lidas'],1)
        self.assertFalse(LeituraNotificacao.objects.filter(notificacao=evento_b,usuario=self.usuario).exists())

    def test_hundred_percent_alerts_have_priority_over_newer_eighty_percent_notices(self):
        self.conta(pago=1000);verificar_budget_financeiro(self.empresa)
        ids_100=set(NotificacaoSistema.objects.filter(empresa=self.empresa,limiar=100).values_list('pk',flat=True))
        for i in range(35):
            NotificacaoSistema.objects.create(empresa=self.empresa,dimensao='projeto',referencia_codigo='extra-'+str(i),
                inicio=date(2026,1,1),fim=date(2026,12,31),limiar=80,titulo='Atenção',mensagem='Atenção')
        itens=self.client.get(self.listar).json()['itens']
        self.assertEqual(len(itens),30)
        self.assertTrue(ids_100.issubset(n['id'] for n in itens))
        self.assertTrue(all(n['tom']=='danger' for n in itens[:6]))

    def test_percentages_below_threshold_are_not_rounded_up_to_100_or_80(self):
        self.conta(pago=Decimal('999.99'));verificar_budget_financeiro(self.empresa)
        self.assertEqual(self.dados()['itens'][0]['percentual_fmt'],'99,99%')
        self.assertFalse(NotificacaoSistema.objects.filter(limiar=100).exists())
        MovimentoFinanceiroOmie.objects.update(valor_pago=Decimal('799.99'))
        self.assertEqual(self.dados()['itens'][0]['percentual_fmt'],'79,99%')

    def test_legacy_monthly_project_budget_emits_annual_alert_even_without_current_month_limit(self):
        self.config.tipos_controle=['produto'];self.config.tipo_controle='produto'
        self.config.periodicidades_controle={'projeto':'mensal'};self.config.save()
        BudgetLimiteCompra.objects.filter(empresa=self.empresa,tipo_controle='projeto').update(mes=1,limite_compra=100)
        self.conta(pago=200,data_previsao=date(2026,1,10))
        verificar_budget_financeiro(self.empresa)
        anual=NotificacaoSistema.objects.filter(empresa=self.empresa,dimensao='projeto',inicio=date(2026,1,1),fim=date(2026,12,31))
        self.assertEqual(anual.count(),4)
        self.assertEqual(anual.filter(limiar=100).count(),2)
        self.assertFalse(NotificacaoSistema.objects.filter(empresa=self.empresa,inicio=date(2026,2,1)).exists())
        verificar_budget_financeiro(self.empresa)
        self.assertEqual(anual.count(),4)
        self.assertEqual(self.client.get(self.listar).json()['nao_lidas'],4)

    def test_notification_check_does_not_scan_finances_without_a_positive_budget(self):
        BudgetLimiteCompra.objects.filter(empresa=self.empresa).update(limite_compra=0)
        with patch('apps.dashboards.budget_notifications.budget_compras') as calcular:
            verificar_budget_financeiro(self.empresa)
            calcular.assert_not_called()
