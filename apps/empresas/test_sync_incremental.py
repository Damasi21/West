import json
from contextlib import ExitStack
from datetime import date
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import Request
from unittest.mock import Mock, patch

from django.test import TestCase, SimpleTestCase, override_settings

from . import omie
from .models import Empresa, IntegracaoOmie, ContaPagarOmie, ContaCorrenteOmie, SincronizacaoOmie


class FiltrosIncrementaisTests(SimpleTestCase):
    @patch("apps.empresas.omie.urlopen")
    def test_filtros_padrao_incluem_inclusao_ou_alteracao_sem_datas_financeiras(self, abrir):
        abrir.return_value.__enter__.return_value.read.return_value = b"{}"
        integracao = Mock(app_key="teste")
        integracao.obter_app_secret.return_value = "teste"
        for nome in ("clientes", "projetos", "produtos", "vendedores",
                     "contas_correntes", "contas_pagar", "contas_receber",
                     "pedidos", "ordens_servico", "contratos"):
            with self.subTest(recurso=nome):
                consultar = getattr(omie, "consultar_" + nome)
                consultar(integracao, 2, inicio=date(2026, 12, 1), fim=date(2026, 12, 17))
                parametros = json.loads(abrir.call_args.args[0].data)["param"][0]
                self.assertEqual(parametros["filtrar_por_data_de"], "01/12/2026")
                self.assertEqual(parametros["filtrar_por_data_ate"], "17/12/2026")
                self.assertNotIn("filtrar_apenas_inclusao", parametros)
                self.assertNotIn("filtrar_apenas_alteracao", parametros)
                consultar(integracao, 1)
                parametros = json.loads(abrir.call_args.args[0].data)["param"][0]
                self.assertNotIn("filtrar_por_data_de", parametros)

    @patch("apps.empresas.omie.urlopen")
    def test_intervalos_independentes_nunca_sao_enviados_juntos(self, abrir):
        abrir.return_value.__enter__.return_value.read.return_value = b"{}"
        integracao = Mock(app_key="teste")
        integracao.obter_app_secret.return_value = "teste"
        for nome, inclusao, alteracao in (
            ("movimentos_financeiros", "dDtIncDe", "dDtAltDe"),
            ("pesq_titulos_financeiros", "dDtIncDe", "dDtAltDe"),
            ("lancamentos_conta_corrente", "dDtIncDe", "dDtAltDe"),
            ("servicos", "dInclusaoInicial", "dAlteracaoInicial"),
            ("nfes_saida", "filtrar_apenas_inclusao", "filtrar_apenas_alteracao"),
        ):
            for tipo, presente, ausente in (
                ("inclusao", inclusao, alteracao), ("alteracao", alteracao, inclusao),
            ):
                with self.subTest(recurso=nome, tipo=tipo):
                    getattr(omie, "consultar_" + nome)(
                        integracao, 2, inicio=date(2026, 12, 1),
                        fim=date(2026, 12, 17), filtro_data=tipo,
                    )
                    parametros = json.loads(abrir.call_args.args[0].data)["param"][0]
                    self.assertIn(presente, parametros)
                    self.assertNotIn(ausente, parametros)
                    self.assertNotIn("dEmiInicial", parametros)
                    self.assertNotIn("dDtVencDe", parametros)
                    self.assertNotIn("dDtPagtoDe", parametros)

    @patch("apps.empresas.omie.urlopen")
    def test_recebimentos_filtram_inclusao_ou_alteracao(self, abrir):
        abrir.return_value.__enter__.return_value.read.return_value = b"{}"
        integracao = Mock(app_key="teste")
        integracao.obter_app_secret.return_value = "teste"
        omie.consultar_recebimentos_nfe(integracao, 1, inicio=date(2026, 12, 1), fim=date(2026, 12, 17))
        parametros = json.loads(abrir.call_args.args[0].data)["param"][0]
        self.assertEqual(parametros["dtAltDe"], "01/12/2026")
        self.assertEqual(parametros["dtAltAte"], "17/12/2026")
        self.assertNotIn("dtEmissaoDe", parametros)


    @patch("apps.empresas.omie.time.sleep")
    @patch("apps.empresas.omie.urlopen")
    def test_ausencia_de_contas_correntes_e_lista_vazia_sem_repetir(self, abrir, dormir):
        abrir.side_effect = HTTPError(omie.CONTAS_CORRENTES_URL, 500, "Internal Server Error", None,
            BytesIO(b'{"faultstring":"ERROR: Nenhuma conta corrente foi encontrada!"}'))
        integracao = Mock(app_key="teste")
        integracao.obter_app_secret.return_value = "teste"
        dados = omie.consultar_contas_correntes(integracao, 1,
            inicio=date(2026, 12, 1), fim=date(2026, 12, 17))
        self.assertEqual(dados["total_de_registros"], 0)
        self.assertEqual(dados.get("ListarContasCorrentes", []), [])
        self.assertTrue(dados["_omie_preservar_ausentes"])
        abrir.assert_called_once()
        dormir.assert_not_called()

    @patch("apps.empresas.omie.urlopen")
    def test_nao_esconde_falhas_reais_nem_ignora_erro_de_escrita(self, abrir):
        for chamada, url, status, detalhe in (
            ("ListarContasCorrentes", omie.CONTAS_CORRENTES_URL, 500, "Credenciais invalidas."),
            ("ListarContasCorrentes", omie.CONTAS_CORRENTES_URL, 500, "Erro interno no servidor"),
            ("ListarContasCorrentes", omie.CONTAS_CORRENTES_URL, 403, "ERROR: Nenhuma conta corrente foi encontrada!"),
            ("AlterarContaCorrente", omie.CONTAS_CORRENTES_URL, 500, "ERROR: Nenhuma conta corrente foi encontrada!"),
            ("ListarClientes", omie.CLIENTES_URL, 500, "ERROR: Nenhuma conta corrente foi encontrada!"),
        ):
            with self.subTest(chamada=chamada, status=status, detalhe=detalhe):
                abrir.side_effect = HTTPError(url, status, "Error", None,
                    BytesIO(json.dumps({"faultstring": detalhe}).encode()))
                request = Request(url, data=json.dumps({"call": chamada, "param": [{"pagina": 1}]}).encode())
                with self.assertRaisesMessage(omie.OmieAPIError, detalhe):
                    omie._abrir_requisicao_omie(request, timeout=1)



@override_settings(OMIE_SYNC_SAFETY_DAYS=0)
class SincronizacaoIncrementalTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nome="Incremental", cnpj="00.000.000/0001-04")
        integracao = IntegracaoOmie(empresa=self.empresa, app_key="teste")
        integracao.definir_app_secret("teste")
        integracao.save()

    def preparar_consultas(self, stack):
        mocks = {}
        for nome in ("clientes", "projetos", "departamentos", "categorias",
                     "tipos_conta_corrente", "contas_correntes", "contas_pagar",
                     "contas_receber", "movimentos_financeiros", "pesq_titulos_financeiros",
                     "lancamentos_conta_corrente", "recebimentos_nfe"):
            mocks[nome] = stack.enter_context(patch("apps.empresas.omie.consultar_" + nome, return_value={}))
        stack.enter_context(patch("apps.empresas.omie._atualizar_resumo_financeiro_empresa", return_value=0))
        stack.enter_context(patch("apps.empresas.omie._atualizar_saldos_extrato_contas_correntes", return_value=0))
        stack.enter_context(patch("apps.empresas.omie.timezone.localdate", return_value=date(2026, 12, 17)))
        return mocks

    def test_tres_periodos_atualizam_titulo_antigo_e_preservam_historico(self):
        antigo = ContaPagarOmie.objects.create(empresa=self.empresa, codigo_lancamento_omie=10,
            status_titulo="EMABERTO", data_emissao=date(2020, 1, 1))
        intocado = ContaPagarOmie.objects.create(empresa=self.empresa, codigo_lancamento_omie=99)
        for periodo, inicio in (("ultimos_30_dias", date(2026, 11, 17)),
                                ("mes_atual", date(2026, 12, 1)),
                                ("ano_atual", date(2026, 1, 1))):
            with self.subTest(periodo=periodo), ExitStack() as stack:
                mocks = self.preparar_consultas(stack)
                mocks["contas_pagar"].return_value = {
                    "total_de_paginas": 1, "total_de_registros": 1,
                    "conta_pagar_cadastro": [{"codigo_lancamento_omie": 10,
                        "data_emissao": "01/01/2020", "status_titulo": "LIQUIDADO"}],
                }
                sync = SincronizacaoOmie.objects.create(empresa=self.empresa,
                    recurso="financeiro", periodo=periodo)
                omie.executar_sincronizacao_omie(sync.pk)
                sync.refresh_from_db()
                self.assertEqual(sync.status, SincronizacaoOmie.Status.CONCLUIDA, sync.erro)
                self.assertEqual(mocks["contas_pagar"].call_args.kwargs, {"inicio": inicio, "fim": date(2026, 12, 17)})
                antigo.refresh_from_db()
                intocado.refresh_from_db()
                self.assertEqual(antigo.status_titulo, "LIQUIDADO")
                self.assertEqual(antigo.data_emissao, date(2020, 1, 1))
                self.assertTrue(intocado.ativo_omie)
                self.assertEqual(ContaPagarOmie.objects.filter(empresa=self.empresa).count(), 2)

    def test_uniao_paginada_deduplica_e_busca_alteracoes_apos_inclusoes(self):
        with ExitStack() as stack:
            mocks = self.preparar_consultas(stack)
            def movimentos(integracao, pagina, **kwargs):
                codigos = {("inclusao", 1): [1], ("inclusao", 2): [2],
                           ("alteracao", 1): [2], ("alteracao", 2): [3]}
                return {"nTotPaginas": 2, "nTotRegistros": 2,
                        "movimentos": [{"codigo": c} for c in codigos[kwargs["filtro_data"], pagina]]}
            mocks["movimentos_financeiros"].side_effect = movimentos
            salvar = stack.enter_context(patch("apps.empresas.omie._salvar_movimentos_financeiros",
                side_effect=lambda empresa, itens: len(itens)))
            sync = SincronizacaoOmie.objects.create(empresa=self.empresa, recurso="financeiro", periodo="mes_atual")
            omie.executar_sincronizacao_omie(sync.pk)
            sync.refresh_from_db()
            self.assertEqual(sync.status, SincronizacaoOmie.Status.CONCLUIDA, sync.erro)
            self.assertEqual(mocks["movimentos_financeiros"].call_count, 4)
            itens = [item["codigo"] for chamada in salvar.call_args_list for item in chamada.args[1]]
            self.assertEqual(itens, [1, 2, 3])
            self.assertEqual(sync.registros_processados, 3)
            self.assertEqual(sync.pagina_atual, sync.total_paginas)

    def test_todos_os_dados_continua_reconciliando_sem_filtros(self):
        antigo = ContaPagarOmie.objects.create(empresa=self.empresa, codigo_lancamento_omie=99)
        with ExitStack() as stack:
            mocks = self.preparar_consultas(stack)
            sync = SincronizacaoOmie.objects.create(empresa=self.empresa, recurso="financeiro", periodo="tudo")
            omie.executar_sincronizacao_omie(sync.pk)
            sync.refresh_from_db()
            self.assertEqual(sync.status, SincronizacaoOmie.Status.CONCLUIDA, sync.erro)
            for mock in mocks.values():
                mock.assert_called_once()
                self.assertNotIn("inicio", mock.call_args.kwargs)
                self.assertNotIn("filtro_data", mock.call_args.kwargs)
            antigo.refresh_from_db()
            self.assertFalse(antigo.ativo_omie)

    def test_falha_na_consulta_de_alteracoes_preserva_historico(self):
        antigo = ContaPagarOmie.objects.create(empresa=self.empresa, codigo_lancamento_omie=99)
        with ExitStack() as stack:
            mocks = self.preparar_consultas(stack)
            def movimentos(integracao, pagina, **kwargs):
                if kwargs["filtro_data"] == "alteracao":
                    raise omie.OmieAPIError("Falha temporaria ao consultar alteracoes")
                return {}
            mocks["movimentos_financeiros"].side_effect = movimentos
            sync = SincronizacaoOmie.objects.create(empresa=self.empresa, recurso="financeiro", periodo="mes_atual")
            omie.executar_sincronizacao_omie(sync.pk)
            sync.refresh_from_db()
            antigo.refresh_from_db()
            self.assertEqual(sync.status, SincronizacaoOmie.Status.ERRO)
            self.assertIn("Falha temporaria", sync.erro)
            self.assertTrue(antigo.ativo_omie)

    @patch("apps.empresas.omie.urlopen")
    def test_financeiro_continua_sem_contas_correntes_e_preserva_as_ja_salvas(self, abrir):
        consultar = omie.consultar_contas_correntes
        conta = ContaCorrenteOmie.objects.create(empresa=self.empresa, codigo_omie=99,
            descricao="Conta historica")
        for periodo in ("mes_atual", "tudo"):
            with self.subTest(periodo=periodo), ExitStack() as stack:
                mocks = self.preparar_consultas(stack)
                mocks["contas_correntes"].side_effect = consultar
                abrir.side_effect = HTTPError(omie.CONTAS_CORRENTES_URL, 500, "Internal Server Error", None,
                    BytesIO(b'{"faultstring":"ERROR: Nenhuma conta corrente foi encontrada!"}'))
                mocks["contas_pagar"].return_value = {
                    "total_de_paginas": 1, "total_de_registros": 1,
                    "conta_pagar_cadastro": [{"codigo_lancamento_omie": 123,
                        "valor_documento": 150, "status_titulo": "EMABERTO"}],
                }
                sync = SincronizacaoOmie.objects.create(empresa=self.empresa, recurso="financeiro", periodo=periodo)
                omie.executar_sincronizacao_omie(sync.pk)
                sync.refresh_from_db()
                conta.refresh_from_db()
                self.assertEqual(sync.status, SincronizacaoOmie.Status.CONCLUIDA, sync.erro)
                self.assertTrue(conta.ativo_omie)
                self.assertEqual(conta.descricao, "Conta historica")
                titulo = ContaPagarOmie.objects.get(empresa=self.empresa, codigo_lancamento_omie=123)
                self.assertEqual(titulo.valor_documento, 150)
                self.assertEqual(sync.registros_processados, 1)
                self.assertFalse(sync.erro)
                self.assertEqual(sync.pagina_atual, sync.total_paginas)

    def test_documento_fiscal_longo_e_preservado_em_contas_pagar_e_receber(self):
        from .models import ContaReceberOmie
        # Read endpoints can return values beyond the documented write limit.
        documento = "DOCUMENTO-FISCAL-" + "1234567890" * 30
        for salvar, modelo in ((omie._salvar_contas_pagar, ContaPagarOmie),
                               (omie._salvar_contas_receber, ContaReceberOmie)):
            with self.subTest(modelo=modelo.__name__):
                item = {"codigo_lancamento_omie": 456, "numero_documento_fiscal": documento,
                        "valor_documento": 100}
                self.assertEqual(salvar(self.empresa, [item]), 1)
                conta = modelo.objects.get(empresa=self.empresa, codigo_lancamento_omie=456)
                self.assertEqual(conta.numero_documento_fiscal, documento)
                self.assertEqual(conta.dados_originais["numero_documento_fiscal"], documento)
                item["numero_documento_fiscal"] = documento + "-ATUALIZADO"
                self.assertEqual(salvar(self.empresa, [item]), 1)
                conta.refresh_from_db()
                self.assertEqual(conta.numero_documento_fiscal, item["numero_documento_fiscal"])
                self.assertEqual(modelo.objects.filter(empresa=self.empresa, codigo_lancamento_omie=456).count(), 1)
