import json
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .models import (
    AcaoUsuarioLog,
    AgendamentoSincronizacaoOmie,
    CadastroOmie,
    CategoriaOmie,
    ContaCorrenteOmie,
    ContaPagarOmie,
    ContaReceberOmie,
    ContaDRE,
    ContratoItemOmie,
    ContratoOmie,
    DepartamentoOmie,
    Empresa,
    EmpresaUsuario,
    IntegracaoOmie,
    LancamentoContaCorrenteOmie,
    LocalEstoqueOmie,
    MetaVendedorComercial,
    MovimentoEstoqueOmie,
    MovimentoFinanceiroOmie,
    NfseOmie,
    OrdemServicoItemOmie,
    OrdemServicoOmie,
    PedidoCompraItemOmie,
    PedidoCompraOmie,
    PedidoItemOmie,
    PedidoOmie,
    PesqTituloFinanceiroOmie,
    PosicaoEstoqueOmie,
    ProdutoFornecedorOmie,
    ProdutoOmie,
    ProjetoOmie,
    RecebimentoNfeItemOmie,
    RecebimentoNfeOmie,
    SaldoPendenteEstoqueOmie,
    ServicoOmie,
    SincronizacaoOmie,
    TipoContaCorrenteOmie,
    VendedorOmie,
)
from .omie import (
    OmieAPIError,
    _salvar_categorias,
    consultar_clientes,
    consultar_contratos,
    consultar_contas_correntes,
    consultar_contas_pagar,
    consultar_contas_receber,
    consultar_extrato_conta_corrente,
    consultar_lancamentos_conta_corrente,
    consultar_locais_estoque,
    consultar_movimento_estoque,
    consultar_movimentos_financeiros,
    consultar_nfses,
    consultar_ordens_servico,
    consultar_pedidos,
    consultar_pedidos_compra,
    consultar_pesq_titulos_financeiros,
    consultar_recebimento_nfe,
    consultar_recebimentos_nfe,
    consultar_posicao_estoque,
    consultar_posicoes_estoque,
    consultar_produtos,
    consultar_produtos_fornecedores,
    consultar_saldos_pendentes_estoque,
    consultar_resumo_financas,
    consultar_servicos,
    consultar_tipos_conta_corrente,
    consultar_vendedores,
    executar_sincronizacao_omie,
    _salvar_movimentos_estoque,
    _salvar_pedidos_compra,
    _salvar_recebimentos_nfe,
)


def arquivo_xlsx(nome_aba, cabecalho, linhas):
    workbook = Workbook()
    ws = workbook.active
    ws.title = nome_aba
    ws.append(cabecalho)
    for linha in linhas:
        ws.append(linha)
    conteudo = BytesIO()
    workbook.save(conteudo)
    return SimpleUploadedFile(
        "planilha.xlsx",
        conteudo.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


class ListaEmpresasTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username="cliente", password="senha-segura"
        )
        self.empresa_permitida = Empresa.objects.create(
            nome="Empresa Permitida Ltda",
            nome_fantasia="Empresa Permitida",
            cnpj="00.000.000/0001-01",
        )
        self.empresa_bloqueada = Empresa.objects.create(
            nome="Empresa Bloqueada Ltda",
            nome_fantasia="Empresa Bloqueada",
            cnpj="00.000.000/0001-02",
        )
        EmpresaUsuario.objects.create(
            empresa=self.empresa_permitida,
            usuario=self.usuario,
            papel=EmpresaUsuario.Papel.VISUALIZADOR,
        )

    def test_usuario_anonimo_e_redirecionado_para_login(self):
        response = self.client.get(reverse("empresas:lista"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('empresas:lista')}",
        )

    def test_cliente_visualiza_apenas_empresa_vinculada(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("empresas:lista"))

        self.assertContains(response, self.empresa_permitida.nome_fantasia)
        self.assertNotContains(response, self.empresa_bloqueada.nome_fantasia)
        self.assertNotContains(response, "Configurações")
        self.assertContains(response, "MD21 BI")
        self.assertContains(response, "/media/logo_elevdata_new.jpg")
        self.assertContains(response, "2026 ELEVDATA")


class UsuariosEmpresaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin_cliente = User.objects.create_user(
            username="admin_cliente",
            password="senha-segura",
        )
        self.gerente = User.objects.create_user(
            username="gerente_cliente",
            password="senha-segura",
        )
        self.empresa = Empresa.objects.create(
            nome="Empresa Usuarios Ltda",
            nome_fantasia="Empresa Usuarios",
            cnpj="00.000.000/0001-99",
        )
        EmpresaUsuario.objects.create(
            empresa=self.empresa,
            usuario=self.admin_cliente,
            papel=EmpresaUsuario.Papel.GESTOR,
        )
        EmpresaUsuario.objects.create(
            empresa=self.empresa,
            usuario=self.gerente,
            papel=EmpresaUsuario.Papel.GESTOR,
            areas_permitidas=["financeiro"],
        )

    def test_card_usuarios_aparece_em_parametros(self):
        self.client.force_login(self.admin_cliente)

        response = self.client.get(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertContains(response, "Usuários")
        self.assertContains(
            response,
            reverse("dashboards:usuarios", kwargs={"empresa_slug": self.empresa.slug}),
        )

    def test_administrador_cadastra_usuario_com_permissoes(self):
        self.client.force_login(self.admin_cliente)

        response = self.client.post(
            reverse("dashboards:usuarios", kwargs={"empresa_slug": self.empresa.slug}),
            {
                "username": "analista_financeiro",
                "first_name": "Ana",
                "email": "ana@empresa.com.br",
                "password": "senha-segura",
                "papel": EmpresaUsuario.Papel.VISUALIZADOR,
                "areas_permitidas": ["financeiro"],
                "dashboards_permitidos": ["financeiro:visao-geral"],
                "ativo": "on",
            },
        )

        self.assertRedirects(
            response,
            reverse("dashboards:usuarios", kwargs={"empresa_slug": self.empresa.slug}),
        )
        from apps.empresas.models import PreCadastroUsuario
        vinculo = PreCadastroUsuario.objects.get(email="ana@empresa.com.br")
        self.assertEqual(vinculo.empresa, self.empresa)
        self.assertEqual(vinculo.papel, EmpresaUsuario.Papel.VISUALIZADOR)
        self.assertEqual(vinculo.areas_permitidas, ["financeiro"])
        self.assertEqual(vinculo.dashboards_permitidos, ["financeiro:visao-geral"])
        self.assertFalse(get_user_model().objects.filter(email="ana@empresa.com.br").exists())

    def test_gestor_nao_edita_adm_white_label(self):
        vinculo_admin = EmpresaUsuario.objects.get(usuario=self.admin_cliente)
        vinculo_admin.papel = EmpresaUsuario.Papel.ADM_WHITE_LABEL
        vinculo_admin.save()
        self.client.force_login(self.gerente)

        response = self.client.get(
            reverse("dashboards:usuarios", kwargs={"empresa_slug": self.empresa.slug}),
            {"editar": vinculo_admin.pk},
        )

        self.assertEqual(response.status_code, 403)


class ConfiguracoesEmpresasTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.administrador = User.objects.create_user(
            username="admin_oeste",
            email="admin@oeste.com",
            password="senha-segura",
            is_staff=True, is_superuser=True,
        )
        self.cliente = User.objects.create_user(
            username="cliente_comum",
            password="senha-segura",
        )
        self.empresa = Empresa.objects.create(
            nome="Cliente Controle Ltda",
            nome_fantasia="Cliente Controle",
            cnpj="12.345.678/0001-91",
        )

    def test_administrador_visualiza_configuracoes_na_tela_inicial(self):
        self.client.force_login(self.administrador)
        response = self.client.get(reverse("empresas:lista"))

        self.assertContains(response, "Configurações")
        self.assertContains(response, reverse("empresas:cadastrar"))
        self.assertNotContains(response, "Controle de log")
        self.assertNotContains(response, "Nova empresa")
        self.assertNotContains(response, "Parâmetros")

    def test_cliente_nao_acessa_configuracoes_diretamente(self):
        self.client.force_login(self.cliente)

        response = self.client.get(reverse("empresas:configuracoes"))

        self.assertEqual(response.status_code, 403)

    def test_administrador_visualiza_controle_de_log(self):
        self.client.force_login(self.administrador)
        AcaoUsuarioLog.objects.create(
            usuario=self.administrador,
            empresa=self.empresa,
            tipo=AcaoUsuarioLog.Tipo.ALTERACAO,
            descricao="Executou alteracao em teste",
            caminho="/teste/",
        )
        AcaoUsuarioLog.objects.create(
            usuario=self.administrador,
            tipo=AcaoUsuarioLog.Tipo.ALTERACAO,
            descricao="Log global fora da empresa",
            caminho="/teste-global/",
        )

        response = self.client.get(
            reverse(
                "dashboards:controle_logs",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Controle de log")
        self.assertContains(response, "Executou alteracao em teste")
        self.assertNotContains(response, "Log global fora da empresa")

    def test_cliente_nao_acessa_controle_de_log(self):
        self.client.force_login(self.cliente)

        response = self.client.get(
            reverse(
                "dashboards:controle_logs",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_login_e_logout_sao_registrados(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "admin@oeste.com", "password": "senha-segura"},
        )
        self.assertEqual(response.status_code, 302)
        self.client.post(reverse("accounts:logout"))

        self.assertTrue(
            AcaoUsuarioLog.objects.filter(
                usuario=self.administrador,
                tipo=AcaoUsuarioLog.Tipo.LOGIN,
            ).exists()
        )
        self.assertTrue(
            AcaoUsuarioLog.objects.filter(
                usuario=self.administrador,
                tipo=AcaoUsuarioLog.Tipo.LOGOUT,
            ).exists()
        )

    def test_acesso_a_modulo_dashboard_e_registrado(self):
        empresa = Empresa.objects.create(
            nome="Cliente Log Ltda",
            nome_fantasia="Cliente Log",
            cnpj="12.345.678/0001-92",
        )
        EmpresaUsuario.objects.create(
            empresa=empresa,
            usuario=self.administrador,
            papel=EmpresaUsuario.Papel.GESTOR,
        )
        self.client.force_login(self.administrador)

        self.client.get(
            reverse(
                "dashboards:area",
                kwargs={"empresa_slug": empresa.slug, "area_slug": "financeiro"},
            )
        )
        self.client.get(
            reverse(
                "dashboards:dashboard",
                kwargs={
                    "empresa_slug": empresa.slug,
                    "area_slug": "financeiro",
                    "dashboard_slug": "visao-geral",
                },
            )
        )

        self.assertTrue(
            AcaoUsuarioLog.objects.filter(
                usuario=self.administrador,
                empresa=empresa,
                tipo=AcaoUsuarioLog.Tipo.MODULO,
            ).exists()
        )
        self.assertTrue(
            AcaoUsuarioLog.objects.filter(
                usuario=self.administrador,
                empresa=empresa,
                tipo=AcaoUsuarioLog.Tipo.DASHBOARD,
            ).exists()
        )

    def test_administrador_cadastra_empresa(self):
        self.client.force_login(self.administrador)

        response = self.client.post(
            reverse("empresas:cadastrar"),
            {
                "nome_fantasia": "Cliente Oeste",
                "nome": "Cliente Oeste Comércio Ltda",
                "cnpj": "12.345.678/0001-90",
                "grupo": "Grupo Oeste",
                "ativa": "on",
            },
        )

        self.assertRedirects(response, reverse("empresas:configuracoes"))
        empresa = Empresa.objects.get(cnpj="12.345.678/0001-90")
        self.assertEqual(empresa.nome_fantasia, "Cliente Oeste")
        self.assertEqual(empresa.grupo, "Grupo Oeste")
        self.assertTrue(empresa.ativa)

    def test_cadastro_rejeita_cnpj_incompleto(self):
        self.client.force_login(self.administrador)

        response = self.client.post(
            reverse("empresas:cadastrar"),
            {
                "nome_fantasia": "Empresa Inválida",
                "nome": "Empresa Inválida Ltda",
                "cnpj": "123",
                "ativa": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Informe um CNPJ com 14 números.")
        self.assertFalse(Empresa.objects.filter(nome_fantasia="Empresa Inválida").exists())


class ParametrosOmieTests(TestCase):
    def setUp(self):
        self.administrador = get_user_model().objects.create_user(
            username="admin_parametros",
            password="senha-segura",
            is_staff=True, is_superuser=True,
        )
        self.cliente = get_user_model().objects.create_user(
            username="cliente_parametros",
            password="senha-segura",
        )
        self.empresa = Empresa.objects.create(
            nome="Empresa OMIE Ltda",
            nome_fantasia="Empresa OMIE",
            cnpj="00.000.000/0001-03",
        )

    def test_cliente_nao_acessa_parametros(self):
        self.client.force_login(self.cliente)
        response = self.client.get(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )
        self.assertEqual(response.status_code, 403)

    def test_gestor_acessa_parametros(self):
        EmpresaUsuario.objects.create(
            empresa=self.empresa,
            usuario=self.cliente,
            papel=EmpresaUsuario.Papel.GESTOR,
        )
        self.client.force_login(self.cliente)

        response = self.client.get(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Par")
        self.assertContains(response, self.empresa.nome_fantasia)

    def test_administrador_seleciona_empresa(self):
        self.client.force_login(self.administrador)
        response = self.client.get(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
        )
        self.assertContains(response, "Credenciais exclusivas de")
        self.assertContains(response, self.empresa.nome_fantasia)
        self.assertContains(response, "Omie")
        self.assertNotContains(response, "Conta Azul")
        self.assertNotContains(response, "Excel")
        self.assertContains(response, "/media/omie_icone.png")
        self.assertNotContains(response, "/media/contaazul_icone.jpg")
        self.assertNotContains(response, "/media/excel_icone.png")
        self.assertNotContains(response, "Selecionar planilha")
        self.assertContains(response, "Sincronizacao")
        self.assertContains(
            response,
            reverse(
                "dashboards:sincronizacao_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
        )
        self.assertNotContains(response, "Limite de 3 atualizacoes por dia.")

    def test_pagina_de_sincronizacao_exibe_configuracao_completa(self):
        self.client.force_login(self.administrador)
        fim = timezone.now()
        SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.CONCLUIDA,
            iniciada_em=fim - timedelta(minutes=15, seconds=7),
            finalizada_em=fim,
            mensagem="Sincronizacao concluida.",
        )

        response = self.client.get(
            reverse(
                "dashboards:sincronizacao_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertContains(response, "Sincronizacao")
        self.assertContains(response, "Sincronizacao automatica ativa")
        self.assertContains(response, "Sincronizacoes automaticas")
        self.assertContains(response, "Dia da semana")
        self.assertContains(response, "Todo dia")
        self.assertContains(response, "multiple")
        self.assertContains(response, "Selecione os dias")
        self.assertContains(response, "Use quando a frequencia for dia da semana.")
        self.assertNotContains(response, "Segure Ctrl")
        self.assertNotContains(response, "Dia especifico do mes")
        self.assertContains(response, "Atualizar dados da OMIE")
        self.assertContains(response, "Inicio da ultima sincronizacao")
        self.assertContains(response, "Finalizacao")
        self.assertContains(response, "Tempo de sincronizacao")
        self.assertContains(response, "15 min")
        self.assertContains(response, "Concluida")

    def test_salva_credenciais_isoladas_e_criptografadas(self):
        self.client.force_login(self.administrador)
        response = self.client.post(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {
                "app_key": "minha-app-key",
                "app_secret": "segredo-super-secreto",
                "ativa": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        integracao = IntegracaoOmie.objects.get(empresa=self.empresa)
        self.assertEqual(integracao.app_key, "minha-app-key")
        self.assertNotEqual(
            integracao.app_secret_criptografado,
            "segredo-super-secreto",
        )
        self.assertEqual(integracao.obter_app_secret(), "segredo-super-secreto")

    def test_edicao_sem_novo_secret_preserva_o_existente(self):
        integracao = IntegracaoOmie(empresa=self.empresa, app_key="key-antiga")
        integracao.definir_app_secret("secret-original")
        integracao.save()
        self.client.force_login(self.administrador)

        self.client.post(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {
                "app_key": "key-nova",
                "app_secret": "",
                "ativa": "on",
            },
        )

        integracao.refresh_from_db()
        self.assertEqual(integracao.app_key, "key-nova")
        self.assertEqual(integracao.obter_app_secret(), "secret-original")

    def test_salva_agendamento_de_sincronizacao_omie(self):
        self.client.force_login(self.administrador)

        response = self.client.post(
            reverse(
                "dashboards:sincronizacao_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {
                "ativo": "on",
                "tipo_agendamento": AgendamentoSincronizacaoOmie.Tipo.DIAS_SEMANA,
                "dias_semana": ["0", "2", "4"],
                "horario_1": "07:00",
                "recurso_1": SincronizacaoOmie.Recurso.FINANCEIRO,
                "periodo_1": SincronizacaoOmie.Periodo.ANO_ATUAL,
                "horario_2": "12:30",
                "recurso_2": SincronizacaoOmie.Recurso.COMERCIAL,
                "periodo_2": SincronizacaoOmie.Periodo.MES_ATUAL,
                "horario_3": "18:00",
                "recurso_3": SincronizacaoOmie.Recurso.ESTOQUE,
                "periodo_3": SincronizacaoOmie.Periodo.TUDO,
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "dashboards:sincronizacao_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
        )
        agendamento = AgendamentoSincronizacaoOmie.objects.get(empresa=self.empresa)
        self.assertTrue(agendamento.ativo)
        self.assertEqual(agendamento.dias_semana, [0, 2, 4])
        self.assertEqual(
            agendamento.horarios,
            [
                {
                    "horario": "07:00",
                    "recurso": SincronizacaoOmie.Recurso.FINANCEIRO,
                    "periodo": SincronizacaoOmie.Periodo.ANO_ATUAL,
                },
                {
                    "horario": "12:30",
                    "recurso": SincronizacaoOmie.Recurso.COMERCIAL,
                    "periodo": SincronizacaoOmie.Periodo.MES_ATUAL,
                },
                {
                    "horario": "18:00",
                    "recurso": SincronizacaoOmie.Recurso.ESTOQUE,
                    "periodo": SincronizacaoOmie.Periodo.TUDO,
                },
            ],
        )
        self.assertEqual(agendamento.atualizado_por, self.administrador)

    def test_agendamento_limita_cinco_horarios_por_dia(self):
        agendamento = AgendamentoSincronizacaoOmie(
            empresa=self.empresa,
            ativo=True,
            horarios=["07:00", "10:00", "13:00", "16:00", "19:00", "22:00"],
        )

        with self.assertRaisesMessage(Exception, "maximo 5 horarios"):
            agendamento.full_clean()


class EstruturaDRETests(TestCase):
    def setUp(self):
        self.administrador = get_user_model().objects.create_user(
            username="admin_dre",
            password="senha-segura",
            is_staff=True, is_superuser=True,
        )
        self.cliente = get_user_model().objects.create_user(
            username="cliente_dre",
            password="senha-segura",
        )
        self.empresa = Empresa.objects.create(
            nome="Empresa DRE Ltda",
            nome_fantasia="Empresa DRE",
            cnpj="00.000.000/0001-05",
        )
        self.url = reverse(
            "dashboards:dre_categorias",
            kwargs={"empresa_slug": self.empresa.slug},
        )

    def test_cards_dre_e_categorias_aparecem_separados_em_parametros(self):
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:parametros",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertContains(response, "<h2>DRE</h2>", html=True)
        self.assertContains(response, "<h2>Categorias</h2>", html=True)
        self.assertNotContains(response, "DRE e Categorias")
        self.assertContains(response, self.url)
        self.assertContains(
            response,
            reverse(
                "dashboards:categorias",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
        )
        self.assertContains(
            response,
            reverse(
                "dashboards:metas",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
        )

    def test_metas_lista_vendedores_e_salva_valores(self):
        vendedor = VendedorOmie.objects.create(
            empresa=self.empresa,
            codigo=101,
            nome="Ana Comercial",
        )
        VendedorOmie.objects.create(
            empresa=self.empresa,
            codigo=102,
            nome="Vendedor inativo",
            inativo=True,
        )
        url = reverse("dashboards:metas", kwargs={"empresa_slug": self.empresa.slug})
        self.client.force_login(self.administrador)

        response = self.client.get(url)

        self.assertContains(response, "Ana Comercial")
        self.assertNotContains(response, "Vendedor inativo")

        response = self.client.post(
            url,
            {
                "ano": "2026",
                "mes": "4",
                f"meta_{vendedor.pk}": "12.500,50",
                "acao": "salvar",
            },
        )

        self.assertRedirects(response, f"{url}?ano=2026&mes=4")
        meta = MetaVendedorComercial.objects.get(vendedor=vendedor)
        self.assertEqual(meta.valor_mensal, Decimal("12500.50"))
        self.assertEqual(meta.ano, 2026)
        self.assertEqual(meta.mes, 4)

    def test_metas_replica_valores_do_mes_ate_dezembro(self):
        vendedor = VendedorOmie.objects.create(
            empresa=self.empresa,
            codigo=101,
            nome="Ana Comercial",
        )
        MetaVendedorComercial.objects.create(
            empresa=self.empresa,
            vendedor=vendedor,
            ano=2026,
            mes=3,
            valor_mensal=Decimal("3000"),
        )
        url = reverse("dashboards:metas", kwargs={"empresa_slug": self.empresa.slug})
        self.client.force_login(self.administrador)

        response = self.client.post(
            url,
            {
                "ano": "2026",
                "mes": "4",
                f"meta_{vendedor.pk}": "12.500,50",
                "acao": "replicar",
            },
        )

        self.assertRedirects(response, f"{url}?ano=2026&mes=4")
        self.assertEqual(
            MetaVendedorComercial.objects.get(
                vendedor=vendedor,
                ano=2026,
                mes=3,
            ).valor_mensal,
            Decimal("3000"),
        )
        for mes in range(4, 13):
            self.assertEqual(
                MetaVendedorComercial.objects.get(
                    vendedor=vendedor,
                    ano=2026,
                    mes=mes,
                ).valor_mensal,
                Decimal("12500.50"),
            )

    def test_usuario_comum_nao_acessa_metas(self):
        self.client.force_login(self.cliente)

        response = self.client.get(
            reverse("dashboards:metas", kwargs={"empresa_slug": self.empresa.slug})
        )

        self.assertEqual(response.status_code, 403)

    def test_usuario_comum_nao_acessa_estrutura_dre(self):
        self.client.force_login(self.cliente)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_cria_conta_pai_e_conta_filha(self):
        self.client.force_login(self.administrador)
        self.client.post(
            self.url,
            {
                "nome": "Receitas operacionais",
                "tipo": "pai",
                "conta_pai": "",
                "sinal": "+",
            },
        )
        pai = ContaDRE.objects.get(nome="Receitas operacionais")

        response = self.client.post(
            self.url,
            {
                "nome": "Receita de vendas",
                "tipo": "filho",
                "conta_pai": pai.pk,
                "sinal": "+",
            },
        )

        self.assertRedirects(response, self.url)
        filha = ContaDRE.objects.get(nome="Receita de vendas")
        self.assertEqual(filha.conta_pai, pai)
        self.assertEqual(filha.nivel, 2)

    def test_conta_filha_exige_conta_pai(self):
        self.client.force_login(self.administrador)

        response = self.client.post(
            self.url,
            {
                "nome": "Conta sem grupo",
                "tipo": "filho",
                "conta_pai": "",
                "sinal": "-",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Selecione a conta pai.")
        self.assertFalse(ContaDRE.objects.filter(nome="Conta sem grupo").exists())

    def test_cria_conta_de_resultado_sem_filhos(self):
        self.client.force_login(self.administrador)

        response = self.client.post(
            self.url,
            {
                "nome": "Receita liquida",
                "tipo": "resultado",
                "conta_pai": "",
                "sinal": "+",
            },
        )

        self.assertRedirects(response, self.url)
        resultado = ContaDRE.objects.get(nome="Receita liquida")
        self.assertIsNone(resultado.conta_pai)
        self.assertEqual(resultado.sinal, ContaDRE.Sinal.RESULTADO)
        self.assertTrue(resultado.eh_resultado)

    def test_conta_de_resultado_nao_pode_receber_filha(self):
        resultado = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Receita liquida",
            sinal=ContaDRE.Sinal.RESULTADO,
            ordem=1,
        )
        self.client.force_login(self.administrador)

        response = self.client.post(
            self.url,
            {
                "nome": "Conta indevida",
                "tipo": "filho",
                "conta_pai": resultado.pk,
                "sinal": "+",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(ContaDRE.objects.filter(nome="Conta indevida").exists())

    def test_reordena_grupos_da_arvore(self):
        primeira = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Primeira",
            sinal="+",
            ordem=1,
        )
        segunda = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Segunda",
            sinal="=",
            ordem=2,
        )
        self.client.force_login(self.administrador)

        response = self.client.post(
            reverse(
                "dashboards:reordenar_contas_dre",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            data=json.dumps(
                {
                    "parent_id": None,
                    "ids": [segunda.pk, primeira.pk],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        primeira.refresh_from_db()
        segunda.refresh_from_db()
        self.assertEqual(segunda.ordem, 1)
        self.assertEqual(primeira.ordem, 2)

    def test_nao_exclui_grupo_com_conta_filha(self):
        pai = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Grupo",
            ordem=1,
        )
        ContaDRE.objects.create(
            empresa=self.empresa,
            conta_pai=pai,
            nome="Filha",
            ordem=1,
        )
        self.client.force_login(self.administrador)

        response = self.client.post(
            reverse(
                "dashboards:excluir_conta_dre",
                kwargs={
                    "empresa_slug": self.empresa.slug,
                    "conta_id": pai.pk,
                },
            )
        )

        self.assertRedirects(response, self.url)
        self.assertTrue(ContaDRE.objects.filter(pk=pai.pk).exists())

    def test_exporta_planilha_dre_com_arvore_e_listas_de_selecao(self):
        pai = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Receitas",
            sinal="+",
            ordem=1,
        )
        ContaDRE.objects.create(
            empresa=self.empresa,
            conta_pai=pai,
            nome="Vendas",
            sinal="-",
            ordem=1,
        )
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:exportar_planilha_dre",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        ws = workbook["DRE"]
        self.assertEqual(
            [ws.cell(1, coluna).value for coluna in range(1, 4)],
            ["Nome da conta DRE", "Tipo", "Operação"],
        )
        self.assertEqual([ws["A2"].value, ws["B2"].value, ws["C2"].value], ["Receitas", "Pai", "+"])
        self.assertEqual([ws["A3"].value, ws["B3"].value, ws["C3"].value], ["Vendas", "Filho", "-"])
        self.assertTrue(ws.data_validations.dataValidation)

    def test_exporta_conta_de_resultado_com_tipo_proprio(self):
        ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Receita liquida",
            sinal=ContaDRE.Sinal.RESULTADO,
            ordem=1,
        )
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:exportar_planilha_dre",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        workbook = load_workbook(BytesIO(response.content))
        ws = workbook["DRE"]
        self.assertEqual(
            [ws["A2"].value, ws["B2"].value, ws["C2"].value],
            ["Receita liquida", "Resultado", "="],
        )

    def test_cria_estrutura_padrao_dre(self):
        atual = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Estrutura antiga",
            ordem=1,
        )
        self.client.force_login(self.administrador)
        url = reverse(
            "dashboards:criar_dre_padrao",
            kwargs={"empresa_slug": self.empresa.slug},
        )

        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 405)

        response = self.client.post(url)

        self.assertRedirects(response, self.url)
        self.assertFalse(ContaDRE.objects.filter(pk=atual.pk).exists())
        self.assertEqual(ContaDRE.objects.filter(empresa=self.empresa).count(), 27)
        receita_bruta = ContaDRE.objects.get(
            empresa=self.empresa,
            nome="Receita Bruta Operacional",
        )
        receitas = ContaDRE.objects.get(
            empresa=self.empresa,
            nome="Receitas Operacionais",
        )
        deducoes = ContaDRE.objects.get(
            empresa=self.empresa,
            nome="(-) Deducoes de Vendas",
        )
        impostos = ContaDRE.objects.get(
            empresa=self.empresa,
            nome="Impostos Sobre Vendas",
        )
        resultado = ContaDRE.objects.get(
            empresa=self.empresa,
            nome="(=) Resultado do Exercicio",
        )
        self.assertIsNone(receita_bruta.conta_pai)
        self.assertEqual(receita_bruta.sinal, "+")
        self.assertEqual(receitas.conta_pai, receita_bruta)
        self.assertEqual(receitas.sinal, "+")
        self.assertEqual(impostos.conta_pai, deducoes)
        self.assertEqual(impostos.sinal, "-")
        self.assertTrue(resultado.eh_resultado)

    def test_botao_dre_padrao_aparece_na_tela(self):
        self.client.force_login(self.administrador)

        response = self.client.get(self.url)

        self.assertContains(response, "DRE Padr")
        self.assertContains(
            response,
            reverse(
                "dashboards:criar_dre_padrao",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
        )
        self.assertContains(
            response,
            "Deseja criar uma estrutura padr",
        )

    def test_importa_planilha_dre_e_monta_relacao_pai_filho(self):
        self.client.force_login(self.administrador)
        planilha = arquivo_xlsx(
            "DRE",
            ("Nome da conta DRE", "Tipo", "Operação"),
            (
                ("Receitas", "Pai", "+"),
                ("Venda de serviços", "Filho", "+"),
                ("Resultado", "Pai", "="),
            ),
        )

        response = self.client.post(
            reverse(
                "dashboards:importar_planilha_dre",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {"planilha": planilha},
        )

        self.assertRedirects(response, self.url)
        receitas = ContaDRE.objects.get(empresa=self.empresa, nome="Receitas")
        venda = ContaDRE.objects.get(empresa=self.empresa, nome="Venda de serviços")
        self.assertEqual(venda.conta_pai, receitas)
        self.assertEqual(venda.ordem, 1)
        self.assertEqual(
            ContaDRE.objects.get(empresa=self.empresa, nome="Resultado").sinal,
            "=",
        )
        self.assertTrue(
            ContaDRE.objects.get(empresa=self.empresa, nome="Resultado").eh_resultado
        )

    def test_importacao_dre_rejeita_resultado_como_filho(self):
        self.client.force_login(self.administrador)
        planilha = arquivo_xlsx(
            "DRE",
            ("Nome da conta DRE", "Tipo", "OperaÃ§Ã£o"),
            (
                ("Receitas", "Pai", "+"),
                ("Receita liquida", "Filho", "="),
            ),
        )

        response = self.client.post(
            reverse(
                "dashboards:importar_planilha_dre",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {"planilha": planilha},
        )

        self.assertRedirects(response, self.url)
        self.assertFalse(ContaDRE.objects.filter(nome="Receita liquida").exists())

    def test_importacao_dre_exige_confirmacao_para_sobrepor(self):
        atual = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Estrutura atual",
            ordem=1,
        )
        self.client.force_login(self.administrador)
        url = reverse(
            "dashboards:importar_planilha_dre",
            kwargs={"empresa_slug": self.empresa.slug},
        )

        response = self.client.post(
            url,
            {
                "planilha": arquivo_xlsx(
                    "DRE",
                    ("Nome da conta DRE", "Tipo", "Operação"),
                    (("Nova estrutura", "Pai", "+"),),
                )
            },
        )

        self.assertRedirects(response, self.url)
        self.assertTrue(ContaDRE.objects.filter(pk=atual.pk).exists())
        self.assertFalse(ContaDRE.objects.filter(nome="Nova estrutura").exists())

        response = self.client.post(
            url,
            {
                "sobrepor": "sim",
                "planilha": arquivo_xlsx(
                    "DRE",
                    ("Nome da conta DRE", "Tipo", "Operação"),
                    (("Nova estrutura", "Pai", "+"),),
                ),
            },
        )

        self.assertRedirects(response, self.url)
        self.assertFalse(ContaDRE.objects.filter(pk=atual.pk).exists())
        self.assertTrue(ContaDRE.objects.filter(nome="Nova estrutura").exists())


class CategoriasOmieTests(TestCase):
    def setUp(self):
        self.administrador = get_user_model().objects.create_user(
            username="admin_categorias",
            password="senha-segura",
            is_staff=True, is_superuser=True,
        )
        self.cliente = get_user_model().objects.create_user(
            username="cliente_categorias",
            password="senha-segura",
        )
        self.empresa = Empresa.objects.create(
            nome="Empresa Categorias Ltda",
            nome_fantasia="Empresa Categorias",
            cnpj="00.000.000/0001-06",
        )
        self.url = reverse(
            "dashboards:categorias",
            kwargs={"empresa_slug": self.empresa.slug},
        )
        self.conta_dre = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Receita operacional",
            ordem=1,
        )
        self.categoria_pai = CategoriaOmie.objects.create(
            empresa=self.empresa,
            codigo="1.01",
            descricao="Receitas",
            conta_receita=True,
        )
        self.categoria_filha = CategoriaOmie.objects.create(
            empresa=self.empresa,
            codigo="1.01.01",
            categoria_superior="1.01",
            descricao="Venda de mercadorias",
            conta_receita=False,
        )
        self.categoria_inativa = CategoriaOmie.objects.create(
            empresa=self.empresa,
            codigo="1.01.02",
            categoria_superior="1.01",
            descricao="Categoria inativa",
            conta_inativa=True,
        )
        self.categoria_transferencia = CategoriaOmie.objects.create(
            empresa=self.empresa,
            codigo="9.99.01",
            descricao="Entrada de Transferencia",
        )

    def test_exibe_apenas_ativas_com_regras_visuais_e_seletor_na_filha(self):
        self.client.force_login(self.administrador)

        response = self.client.get(self.url)

        self.assertContains(response, self.categoria_pai.codigo)
        self.assertContains(response, self.categoria_filha.codigo)
        self.assertNotContains(response, self.categoria_inativa.descricao)
        self.assertNotContains(response, self.categoria_transferencia.descricao)
        self.assertContains(response, "is-revenue")
        self.assertContains(response, "is-expense")
        self.assertContains(response, "is-parent")
        self.assertContains(response, "Salvar associações", count=2)
        self.assertNotContains(
            response,
            f'name="conta_dre_{self.categoria_pai.pk}"',
        )
        self.assertContains(
            response,
            f'name="conta_dre_{self.categoria_filha.pk}"',
        )

    def test_salva_vinculo_da_categoria_filha_com_conta_dre(self):
        self.client.force_login(self.administrador)

        response = self.client.post(
            self.url,
            {
                f"conta_dre_{self.categoria_filha.pk}": self.conta_dre.pk,
            },
        )

        self.assertRedirects(response, self.url)
        self.categoria_filha.refresh_from_db()
        self.assertEqual(self.categoria_filha.conta_dre, self.conta_dre)

    def test_nao_oferece_conta_de_resultado_para_categoria(self):
        resultado = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Receita liquida",
            sinal=ContaDRE.Sinal.RESULTADO,
            ordem=2,
        )
        self.client.force_login(self.administrador)

        response = self.client.get(self.url)

        self.assertContains(response, self.conta_dre.nome)
        self.assertNotContains(response, f'value="{resultado.pk}"')

    def test_rejeita_vinculo_de_categoria_com_conta_de_resultado(self):
        resultado = ContaDRE.objects.create(
            empresa=self.empresa,
            nome="Receita liquida",
            sinal=ContaDRE.Sinal.RESULTADO,
            ordem=2,
        )
        self.client.force_login(self.administrador)

        response = self.client.post(
            self.url,
            {
                f"conta_dre_{self.categoria_filha.pk}": resultado.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.categoria_filha.refresh_from_db()
        self.assertIsNone(self.categoria_filha.conta_dre)

    def test_rejeita_conta_dre_de_outra_empresa(self):
        outra_empresa = Empresa.objects.create(
            nome="Outra Empresa Categorias Ltda",
            nome_fantasia="Outra Empresa Categorias",
            cnpj="00.000.000/0001-07",
        )
        conta_externa = ContaDRE.objects.create(
            empresa=outra_empresa,
            nome="Conta externa",
        )
        self.client.force_login(self.administrador)

        response = self.client.post(
            self.url,
            {
                f"conta_dre_{self.categoria_filha.pk}": conta_externa.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Uma das contas DRE selecionadas é inválida.")
        self.categoria_filha.refresh_from_db()
        self.assertIsNone(self.categoria_filha.conta_dre)

    def test_usuario_comum_nao_acessa_categorias(self):
        self.client.force_login(self.cliente)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_exporta_categorias_com_contas_dre_para_selecao(self):
        self.categoria_filha.conta_dre = self.conta_dre
        self.categoria_filha.save(update_fields=["conta_dre"])
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:exportar_planilha_categorias",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        ws = workbook["Categorias"]
        self.assertEqual([ws["A1"].value, ws["B1"].value], ["Categoria", "Conta DRE"])
        self.assertEqual(
            ws["A2"].value,
            f"{self.categoria_pai.codigo} - {self.categoria_pai.descricao}",
        )
        self.assertEqual(ws["B3"].value, self.conta_dre.nome)
        valores_categoria = [cell.value for cell in ws["A"] if cell.value]
        self.assertNotIn(
            f"{self.categoria_transferencia.codigo} - {self.categoria_transferencia.descricao}",
            valores_categoria,
        )
        self.assertTrue(ws.data_validations.dataValidation)

    def test_importa_associacoes_de_categorias_pela_planilha(self):
        self.client.force_login(self.administrador)
        planilha = arquivo_xlsx(
            "Categorias",
            ("Categoria", "Conta DRE"),
            (
                (
                    f"{self.categoria_pai.codigo} - {self.categoria_pai.descricao}",
                    "",
                ),
                (
                    f"{self.categoria_filha.codigo} - {self.categoria_filha.descricao}",
                    self.conta_dre.nome,
                ),
            ),
        )

        response = self.client.post(
            reverse(
                "dashboards:importar_planilha_categorias",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {"planilha": planilha},
        )

        self.assertRedirects(response, self.url)
        self.categoria_filha.refresh_from_db()
        self.assertEqual(self.categoria_filha.conta_dre, self.conta_dre)

    def test_importacao_ignora_categoria_de_transferencia_no_de_para(self):
        self.client.force_login(self.administrador)
        planilha = arquivo_xlsx(
            "Categorias",
            ("Categoria", "Conta DRE"),
            (
                (
                    f"{self.categoria_transferencia.codigo} - {self.categoria_transferencia.descricao}",
                    self.conta_dre.nome,
                ),
            ),
        )

        response = self.client.post(
            reverse(
                "dashboards:importar_planilha_categorias",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {"planilha": planilha},
        )

        self.assertRedirects(response, self.url)
        self.categoria_transferencia.refresh_from_db()
        self.assertIsNone(self.categoria_transferencia.conta_dre)


class SincronizacaoClientesOmieTests(TestCase):
    def _url_parada(self, sincronizacao, empresa=None):
        return reverse("dashboards:parar_sincronizacao_omie", kwargs={
            "empresa_slug": (empresa or self.empresa).slug,
            "sincronizacao_id": sincronizacao.pk,
        })

    def test_parada_afeta_apenas_execucao_escolhida_e_e_idempotente(self):
        self.client.force_login(self.administrador)
        ativa = SincronizacaoOmie.objects.create(
            empresa=self.empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        pendente = SincronizacaoOmie.objects.create(empresa=self.empresa)
        outra_empresa = Empresa.objects.create(nome="Outra", cnpj="00.000.000/0001-98")
        outra = SincronizacaoOmie.objects.create(
            empresa=outra_empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        response = self.client.post(self._url_parada(ativa))
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()["parada_solicitada"])
        ativa.refresh_from_db()
        instante = ativa.parada_solicitada_em
        self.assertEqual(ativa.parada_solicitada_por, self.administrador)
        self.assertEqual(ativa.status, SincronizacaoOmie.Status.EM_ANDAMENTO)
        self.assertEqual(self.client.post(self._url_parada(ativa)).status_code, 202)
        ativa.refresh_from_db()
        self.assertEqual(ativa.parada_solicitada_em, instante)
        for sincronizacao in (pendente, outra):
            sincronizacao.refresh_from_db()
            self.assertIsNone(sincronizacao.parada_solicitada_em)

    def test_parada_rejeita_status_nao_ativo(self):
        self.client.force_login(self.administrador)
        for status in ("pendente", "concluida", "erro", "interrompida"):
            with self.subTest(status=status):
                sincronizacao = SincronizacaoOmie.objects.create(empresa=self.empresa, status=status)
                self.assertEqual(self.client.post(self._url_parada(sincronizacao)).status_code, 409)
                sincronizacao.refresh_from_db()
                self.assertIsNone(sincronizacao.parada_solicitada_em)

    def test_parada_exige_admin_post_e_empresa_correta(self):
        ativa = SincronizacaoOmie.objects.create(
            empresa=self.empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        usuario = get_user_model().objects.create_user(username="sem_permissao")
        self.client.force_login(usuario)
        self.assertEqual(self.client.post(self._url_parada(ativa)).status_code, 403)
        self.client.force_login(self.administrador)
        self.assertEqual(self.client.get(self._url_parada(ativa)).status_code, 405)
        outra = Empresa.objects.create(nome="Outra", cnpj="00.000.000/0001-98")
        self.assertEqual(self.client.post(self._url_parada(ativa, outra)).status_code, 404)
        ativa.refresh_from_db()
        self.assertIsNone(ativa.parada_solicitada_em)

    def test_worker_para_entre_paginas_preservando_dados_e_contexto(self):
        from .omie import _sincronizacao_em_execucao, _salvar_clientes

        sincronizacao = SincronizacaoOmie.objects.create(
            empresa=self.empresa, recurso=SincronizacaoOmie.Recurso.COMERCIAL,
        )
        antigo = CadastroOmie.objects.create(
            empresa=self.empresa, codigo_cliente_omie=99, razao_social="Antigo",
        )
        consultas = [
            "consultar_clientes", "consultar_projetos", "consultar_departamentos",
            "consultar_vendedores", "consultar_produtos", "consultar_categorias",
            "consultar_servicos", "consultar_contratos", "consultar_ordens_servico",
            "consultar_nfses", "consultar_pedidos",
        ]
        mocks = {}
        for nome in consultas:
            patcher = patch(f"apps.empresas.omie.{nome}", return_value={})
            mocks[nome] = patcher.start()
            self.addCleanup(patcher.stop)
        mocks["consultar_clientes"].return_value = {
            "total_de_paginas": 2, "total_de_registros": 2,
            "clientes_cadastro": [{"codigo_cliente_omie": 1, "razao_social": "Novo"}],
        }

        def salvar_e_solicitar(empresa, itens):
            total = _salvar_clientes(empresa, itens)
            SincronizacaoOmie.objects.filter(pk=sincronizacao.pk).update(
                parada_solicitada_em=timezone.now(),
            )
            return total

        with patch("apps.empresas.omie._salvar_clientes", side_effect=salvar_e_solicitar), patch(
            "apps.empresas.omie._desativar_registros_ausentes_na_omie",
        ) as desativar:
            executar_sincronizacao_omie(sincronizacao.pk)
            desativar.assert_not_called()
        sincronizacao.refresh_from_db()
        self.assertEqual(sincronizacao.status, SincronizacaoOmie.Status.INTERROMPIDA)
        self.assertEqual(sincronizacao.registros_processados, 1)
        self.assertIsNotNone(sincronizacao.finalizada_em)
        self.assertTrue(CadastroOmie.objects.filter(empresa=self.empresa, codigo_cliente_omie=1).exists())
        antigo.refresh_from_db()
        self.assertTrue(antigo.ativo_omie)
        self.assertEqual(mocks["consultar_clientes"].call_count, 1)
        self.assertIsNone(_sincronizacao_em_execucao.get())

    def test_tela_prioriza_execucao_ativa_sobre_fila_mais_recente(self):
        self.client.force_login(self.administrador)
        ativa = SincronizacaoOmie.objects.create(
            empresa=self.empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        SincronizacaoOmie.objects.create(empresa=self.empresa)
        response = self.client.get(reverse("dashboards:sincronizacao_omie", kwargs={
            "empresa_slug": self.empresa.slug,
        }))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["ultima_sincronizacao"], ativa)
        self.assertContains(response, "data-sync-stop")

    def test_consultas_verificam_parada_sem_afetar_outro_contexto(self):
        from .omie import (
            SincronizacaoOmieInterrompida, _abrir_requisicao_omie,
            _sincronizacao_em_execucao,
        )
        parada = SincronizacaoOmie.objects.create(
            empresa=self.empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            parada_solicitada_em=timezone.now(),
        )
        outra = SincronizacaoOmie.objects.create(
            empresa=self.empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        with patch("apps.empresas.omie.urlopen") as abrir:
            token = _sincronizacao_em_execucao.set(parada.pk)
            try:
                with self.assertRaises(SincronizacaoOmieInterrompida):
                    _abrir_requisicao_omie("request", timeout=30)
                abrir.assert_not_called()
            finally:
                _sincronizacao_em_execucao.reset(token)
            token = _sincronizacao_em_execucao.set(outra.pk)
            try:
                _abrir_requisicao_omie("request", timeout=30)
                abrir.assert_called_once()
            finally:
                _sincronizacao_em_execucao.reset(token)

    def setUp(self):
        patcher = patch("apps.empresas.omie.consultar_nfes_saida", return_value={
            "total_de_paginas": 1, "total_de_registros": 0, "nfCadastro": [],
        })
        self.consultar_nfes_saida_mock = patcher.start()
        self.addCleanup(patcher.stop)
        self.administrador = get_user_model().objects.create_user(
            username="admin_sync_omie",
            password="senha-segura",
            is_staff=True, is_superuser=True,
        )
        self.empresa = Empresa.objects.create(
            nome="Empresa Sync OMIE Ltda",
            nome_fantasia="Empresa Sync OMIE",
            cnpj="00.000.000/0001-04",
        )
        self.integracao = IntegracaoOmie(
            empresa=self.empresa,
            app_key="app-key",
        )
        self.integracao.definir_app_secret("app-secret")
        self.integracao.save()

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie")
    def test_endpoint_adiciona_sincronizacao_manual_a_fila(self, enfileirar_mock):
        self.client.force_login(self.administrador)
        response = self.client.post(
            reverse(
                "dashboards:sincronizar_clientes_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {
                "recurso": SincronizacaoOmie.Recurso.FINANCEIRO,
                "periodo": SincronizacaoOmie.Periodo.ANO_ATUAL,
            },
        )

        self.assertEqual(response.status_code, 202)
        sincronizacao = SincronizacaoOmie.objects.get(empresa=self.empresa)
        self.assertEqual(response.json()["status"], SincronizacaoOmie.Status.PENDENTE)
        self.assertEqual(sincronizacao.origem, SincronizacaoOmie.Origem.MANUAL)
        self.assertEqual(sincronizacao.disparada_por, self.administrador)
        self.assertEqual(sincronizacao.recurso, SincronizacaoOmie.Recurso.FINANCEIRO)
        self.assertEqual(sincronizacao.periodo, SincronizacaoOmie.Periodo.ANO_ATUAL)
        enfileirar_mock.assert_called_once_with(sincronizacao)

    def test_sincronizacao_manual_usa_fila_propria(self):
        from .tasks import FILA_OMIE_MANUAL, fila_sincronizacao_omie

        sincronizacao = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            recurso=SincronizacaoOmie.Recurso.COMPLETA,
            periodo=SincronizacaoOmie.Periodo.TUDO,
        )

        self.assertEqual(fila_sincronizacao_omie(sincronizacao), FILA_OMIE_MANUAL)

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie")
    def test_manual_e_criada_com_automatica_pendente_e_agendamento_desligado(self, enfileirar_mock):
        self.client.force_login(self.administrador)
        AgendamentoSincronizacaoOmie.objects.create(empresa=self.empresa, ativo=False)
        automatica = SincronizacaoOmie.objects.create(
            empresa=self.empresa, origem=SincronizacaoOmie.Origem.AGENDADA,
        )
        url = reverse("dashboards:sincronizar_clientes_omie", kwargs={
            "empresa_slug": self.empresa.slug,
        })
        response = self.client.post(url, {"recurso": "comercial", "periodo": "ano_atual"})
        self.assertEqual(response.status_code, 202)
        manual = SincronizacaoOmie.objects.get(pk=response.json()["id"])
        self.assertNotEqual(manual.pk, automatica.pk)
        self.assertEqual(manual.origem, SincronizacaoOmie.Origem.MANUAL)
        self.assertEqual(manual.recurso, "comercial")
        enfileirar_mock.assert_called_once_with(manual)
        response = self.client.post(url)
        self.assertEqual(response.json()["id"], manual.pk)
        self.assertEqual(enfileirar_mock.call_count, 1)

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie")
    def test_manual_preserva_execucao_em_andamento_da_empresa(self, enfileirar_mock):
        self.client.force_login(self.administrador)
        ativa = SincronizacaoOmie.objects.create(
            empresa=self.empresa, origem=SincronizacaoOmie.Origem.AGENDADA,
            status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        response = self.client.post(reverse("dashboards:sincronizar_clientes_omie", kwargs={
            "empresa_slug": self.empresa.slug,
        }))
        self.assertEqual(response.json()["id"], ativa.pk)
        enfileirar_mock.assert_not_called()

    def test_base_sem_credenciais_exibe_motivo_e_nao_cria_execucao(self):
        self.integracao.delete()
        self.client.force_login(self.administrador)
        kwargs = {"empresa_slug": self.empresa.slug}
        response = self.client.get(reverse("dashboards:sincronizacao_omie", kwargs=kwargs))
        self.assertContains(response, "Cadastre a App Key e o App Secret desta empresa")
        self.assertContains(response, "Configurar integracao OMIE")
        response = self.client.post(reverse("dashboards:sincronizar_clientes_omie", kwargs=kwargs))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.empresa.sincronizacoes_omie.exists())

    def test_integracao_inativa_exibe_motivo(self):
        self.integracao.ativa = False
        self.integracao.save(update_fields=["ativa"])
        self.client.force_login(self.administrador)
        response = self.client.get(reverse("dashboards:sincronizacao_omie", kwargs={
            "empresa_slug": self.empresa.slug,
        }))
        self.assertContains(response, "Ative a integracao OMIE desta empresa")

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie", side_effect=ConnectionError("broker indisponivel"))
    def test_falha_ao_enfileirar_manual_nao_deixa_execucao_presa(self, enfileirar_mock):
        self.client.force_login(self.administrador)
        url = reverse("dashboards:sincronizar_clientes_omie", kwargs={
            "empresa_slug": self.empresa.slug,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], SincronizacaoOmie.Status.ERRO)
        sincronizacao = SincronizacaoOmie.objects.get(empresa=self.empresa)
        self.assertIsNotNone(sincronizacao.finalizada_em)
        self.assertIsNone(sincronizacao.enfileirada_em)
        enfileirar_mock.side_effect = None
        self.assertEqual(self.client.post(url).status_code, 202)
        self.assertEqual(self.empresa.sincronizacoes_omie.count(), 2)

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie")
    def test_falha_apos_worker_iniciar_nao_sobrescreve_execucao(self, enfileirar_mock):
        def iniciar_e_falhar(sincronizacao):
            SincronizacaoOmie.objects.filter(pk=sincronizacao.pk).update(
                status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            )
            raise ConnectionError("falha posterior")

        enfileirar_mock.side_effect = iniciar_e_falhar
        self.client.force_login(self.administrador)
        response = self.client.post(reverse("dashboards:sincronizar_clientes_omie", kwargs={
            "empresa_slug": self.empresa.slug,
        }))
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], SincronizacaoOmie.Status.EM_ANDAMENTO)

    @patch("apps.empresas.tasks.executar_sincronizacao_omie_task.apply_async")
    def test_enfileirar_manual_atualiza_status_visivel(self, apply_async_mock):
        class Resultado:
            id = "manual-task-id"

        apply_async_mock.return_value = Resultado()
        sincronizacao = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            recurso=SincronizacaoOmie.Recurso.COMPLETA,
            periodo=SincronizacaoOmie.Periodo.TUDO,
        )
        from .tasks import FILA_OMIE_MANUAL, enfileirar_sincronizacao_omie

        enfileirar_sincronizacao_omie(sincronizacao)

        sincronizacao.refresh_from_db()
        apply_async_mock.assert_called_once_with(
            args=[sincronizacao.pk],
            queue=FILA_OMIE_MANUAL,
        )
        self.assertEqual(sincronizacao.celery_task_id, "manual-task-id")
        self.assertIsNotNone(sincronizacao.enfileirada_em)
        self.assertIn("Aguardando inicio", sincronizacao.mensagem)

    def test_sincronizacao_agendada_mantem_fila_por_escopo(self):
        from .tasks import FILA_OMIE_FAST, FILA_OMIE_FULL, fila_sincronizacao_omie

        completa = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.AGENDADA,
            recurso=SincronizacaoOmie.Recurso.COMPLETA,
            periodo=SincronizacaoOmie.Periodo.TUDO,
        )
        financeira = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.AGENDADA,
            recurso=SincronizacaoOmie.Recurso.FINANCEIRO,
            periodo=SincronizacaoOmie.Periodo.ANO_ATUAL,
        )

        self.assertEqual(fila_sincronizacao_omie(completa), FILA_OMIE_FULL)
        self.assertEqual(fila_sincronizacao_omie(financeira), FILA_OMIE_FAST)

    @patch("apps.empresas.tasks.executar_sincronizacao_omie")
    def test_worker_manual_nao_aguarda_pendente_anterior(self, executar_mock):
        SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.AGENDADA,
            status=SincronizacaoOmie.Status.PENDENTE,
            recurso=SincronizacaoOmie.Recurso.COMPLETA,
            periodo=SincronizacaoOmie.Periodo.TUDO,
        )
        manual = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            status=SincronizacaoOmie.Status.PENDENTE,
            recurso=SincronizacaoOmie.Recurso.COMPLETA,
            periodo=SincronizacaoOmie.Periodo.TUDO,
        )
        from .tasks import executar_sincronizacao_omie_task

        resultado = executar_sincronizacao_omie_task.run(manual.pk)

        self.assertEqual(resultado, "concluida")
        executar_mock.assert_called_once_with(manual.pk)

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie")
    def test_endpoint_manual_usa_fallback_para_opcoes_invalidas(self, enfileirar_mock):
        self.client.force_login(self.administrador)
        response = self.client.post(
            reverse(
                "dashboards:sincronizar_clientes_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            ),
            {"recurso": "invalido", "periodo": "invalido"},
        )

        self.assertEqual(response.status_code, 202)
        sincronizacao = SincronizacaoOmie.objects.get(empresa=self.empresa)
        self.assertEqual(sincronizacao.recurso, SincronizacaoOmie.Recurso.COMPLETA)
        self.assertEqual(sincronizacao.periodo, SincronizacaoOmie.Periodo.TUDO)
        enfileirar_mock.assert_called_once_with(sincronizacao)

    @patch("apps.empresas.views.enfileirar_sincronizacao_omie")
    def test_nova_sincronizacao_substitui_pendente_obsoleta(self, enfileirar_mock):
        obsoleta = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            mensagem="Sincronização abandonada",
        )
        SincronizacaoOmie.objects.filter(pk=obsoleta.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )
        self.client.force_login(self.administrador)

        response = self.client.post(
            reverse(
                "dashboards:sincronizar_clientes_omie",
                kwargs={"empresa_slug": self.empresa.slug},
            )
        )

        self.assertEqual(response.status_code, 202)
        obsoleta.refresh_from_db()
        self.assertEqual(obsoleta.status, SincronizacaoOmie.Status.ERRO)
        nova = SincronizacaoOmie.objects.exclude(pk=obsoleta.pk).get()
        self.assertEqual(response.json()["id"], nova.pk)
        enfileirar_mock.assert_called_once_with(nova)

    def test_polling_encerra_sincronizacao_obsoleta(self):
        obsoleta = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            mensagem="Processando",
        )
        SincronizacaoOmie.objects.filter(pk=obsoleta.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:status_sincronizacao_omie",
                kwargs={
                    "empresa_slug": self.empresa.slug,
                    "sincronizacao_id": obsoleta.pk,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], SincronizacaoOmie.Status.ERRO)
        self.assertIn("mais de 30 minutos", response.json()["erro"])

    def test_polling_encerra_sincronizacao_enfileirada_obsoleta_sem_execucao_ativa(self):
        pendente = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.PENDENTE,
            mensagem="Sincronizacao adicionada a fila.",
            enfileirada_em=timezone.now(),
            celery_task_id="task-test",
        )
        SincronizacaoOmie.objects.filter(pk=pendente.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:status_sincronizacao_omie",
                kwargs={
                    "empresa_slug": self.empresa.slug,
                    "sincronizacao_id": pendente.pk,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["status"],
            SincronizacaoOmie.Status.ERRO,
        )
        pendente.refresh_from_db()
        self.assertEqual(pendente.status, SincronizacaoOmie.Status.ERRO)
        self.assertIn("mais de 30 minutos", pendente.erro)

    def test_polling_mantem_pendente_enfileirada_quando_ha_execucao_ativa(self):
        SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            mensagem="Processando",
        )
        pendente = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.PENDENTE,
            mensagem="Sincronizacao adicionada a fila.",
            enfileirada_em=timezone.now(),
            celery_task_id="task-test",
        )
        SincronizacaoOmie.objects.filter(pk=pendente.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:status_sincronizacao_omie",
                kwargs={
                    "empresa_slug": self.empresa.slug,
                    "sincronizacao_id": pendente.pk,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], SincronizacaoOmie.Status.PENDENTE)
        pendente.refresh_from_db()
        self.assertEqual(pendente.status, SincronizacaoOmie.Status.PENDENTE)

    @patch("apps.empresas.views._encerrar_sincronizacoes_omie_obsoletas")
    def test_polling_de_sincronizacao_ativa_nao_escreve_no_banco(
        self,
        encerrar_mock,
    ):
        ativa = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            mensagem="Processando",
        )
        self.client.force_login(self.administrador)

        response = self.client.get(
            reverse(
                "dashboards:status_sincronizacao_omie",
                kwargs={
                    "empresa_slug": self.empresa.slug,
                    "sincronizacao_id": ativa.pk,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["status"],
            SincronizacaoOmie.Status.EM_ANDAMENTO,
        )
        self.assertIn("iniciada_em", response.json())
        self.assertIn("finalizada_em", response.json())
        self.assertIn("duracao", response.json())
        encerrar_mock.assert_not_called()

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_executa_sincronizacao_manual_pendente(self, executar_mock):
        sincronizacao = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            recurso=SincronizacaoOmie.Recurso.COMPLETA,
            mensagem="Sincronizacao manual adicionada a fila.",
        )
        saida = StringIO()

        call_command("executar_sincronizacoes_agendadas", stdout=saida)

        executar_mock.assert_called_once_with(sincronizacao)
        self.assertIn("Enfileirando pendente", saida.getvalue())
        self.assertIn("Sincronizacoes criadas/enfileiradas: 1", saida.getvalue())

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_encerra_pendente_obsoleta_antes_de_executar(self, executar_mock):
        obsoleta = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            mensagem="Sincronizacao abandonada",
        )
        SincronizacaoOmie.objects.filter(pk=obsoleta.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )

        call_command("executar_sincronizacoes_agendadas", stdout=StringIO())

        obsoleta.refresh_from_db()
        self.assertEqual(obsoleta.status, SincronizacaoOmie.Status.ERRO)
        executar_mock.assert_not_called()

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_encerra_pendente_enfileirada_obsoleta_sem_execucao_ativa(self, executar_mock):
        enfileirada = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            mensagem="Sincronizacao manual adicionada a fila.",
            enfileirada_em=timezone.now(),
            celery_task_id="task-test",
        )
        SincronizacaoOmie.objects.filter(pk=enfileirada.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )

        call_command("executar_sincronizacoes_agendadas", stdout=StringIO())

        enfileirada.refresh_from_db()
        self.assertEqual(enfileirada.status, SincronizacaoOmie.Status.ERRO)
        executar_mock.assert_not_called()

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_mantem_pendente_enfileirada_quando_ha_execucao_ativa(self, executar_mock):
        SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            mensagem="Processando",
        )
        enfileirada = SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            origem=SincronizacaoOmie.Origem.MANUAL,
            mensagem="Sincronizacao manual adicionada a fila.",
            enfileirada_em=timezone.now(),
            celery_task_id="task-test",
        )
        SincronizacaoOmie.objects.filter(pk=enfileirada.pk).update(
            atualizada_em=timezone.now() - timedelta(hours=1)
        )

        call_command("executar_sincronizacoes_agendadas", stdout=StringIO())

        enfileirada.refresh_from_db()
        self.assertEqual(enfileirada.status, SincronizacaoOmie.Status.PENDENTE)
        executar_mock.assert_not_called()

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_executa_sincronizacao_agendada_vencida(self, executar_mock):
        horario = (timezone.localtime() - timedelta(minutes=5)).strftime("%H:%M")
        agendamento = AgendamentoSincronizacaoOmie.objects.create(
            empresa=self.empresa,
            ativo=True,
            tipo_agendamento=AgendamentoSincronizacaoOmie.Tipo.TODO_DIA,
            horarios=[
                {
                    "horario": horario,
                    "recurso": SincronizacaoOmie.Recurso.FINANCEIRO,
                    "periodo": SincronizacaoOmie.Periodo.ANO_ATUAL,
                }
            ],
        )
        saida = StringIO()

        call_command("executar_sincronizacoes_agendadas", stdout=saida)

        sincronizacao = SincronizacaoOmie.objects.get(
            empresa=self.empresa,
            agendamento=agendamento,
        )
        self.assertEqual(sincronizacao.origem, SincronizacaoOmie.Origem.AGENDADA)
        self.assertEqual(sincronizacao.recurso, SincronizacaoOmie.Recurso.FINANCEIRO)
        self.assertEqual(sincronizacao.periodo, SincronizacaoOmie.Periodo.ANO_ATUAL)
        self.assertIsNotNone(sincronizacao.agendada_para)
        executar_mock.assert_called_once_with(sincronizacao)
        self.assertIn("Sincronizacoes criadas/enfileiradas: 1", saida.getvalue())

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_nao_duplica_mesmo_horario_agendado(self, executar_mock):
        def marcar_enfileirada(sincronizacao):
            SincronizacaoOmie.objects.filter(pk=sincronizacao.pk).update(
                enfileirada_em=timezone.now(),
                celery_task_id="task-test",
            )

        executar_mock.side_effect = marcar_enfileirada
        horario = (timezone.localtime() - timedelta(minutes=5)).strftime("%H:%M")
        agendamento = AgendamentoSincronizacaoOmie.objects.create(
            empresa=self.empresa,
            ativo=True,
            tipo_agendamento=AgendamentoSincronizacaoOmie.Tipo.TODO_DIA,
            horarios=[horario],
        )

        call_command("executar_sincronizacoes_agendadas", stdout=StringIO())
        call_command("executar_sincronizacoes_agendadas", stdout=StringIO())

        self.assertEqual(
            SincronizacaoOmie.objects.filter(agendamento=agendamento).count(),
            1,
        )
        executar_mock.assert_called_once()

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_executa_horario_vencido_fora_da_tolerancia(self, executar_mock):
        horario = (timezone.localtime() - timedelta(hours=2)).strftime("%H:%M")
        agendamento = AgendamentoSincronizacaoOmie.objects.create(
            empresa=self.empresa,
            ativo=True,
            tipo_agendamento=AgendamentoSincronizacaoOmie.Tipo.TODO_DIA,
            horarios=[horario],
        )

        call_command(
            "executar_sincronizacoes_agendadas",
            tolerancia_minutos=10,
            stdout=StringIO(),
        )

        sincronizacao = SincronizacaoOmie.objects.get(agendamento=agendamento)
        executar_mock.assert_called_once_with(sincronizacao)

    @patch(
        "apps.empresas.management.commands.executar_sincronizacoes_agendadas.enfileirar_sincronizacao_omie"
    )
    def test_command_enfileira_horarios_vencidos_se_empresa_tem_execucao_ativa(
        self,
        executar_mock,
    ):
        primeiro = (timezone.localtime() - timedelta(hours=3)).strftime("%H:%M")
        segundo = (timezone.localtime() - timedelta(hours=2)).strftime("%H:%M")
        terceiro = (timezone.localtime() - timedelta(hours=1)).strftime("%H:%M")
        agendamento = AgendamentoSincronizacaoOmie.objects.create(
            empresa=self.empresa,
            ativo=True,
            tipo_agendamento=AgendamentoSincronizacaoOmie.Tipo.TODO_DIA,
            horarios=[
                {
                    "horario": primeiro,
                    "recurso": SincronizacaoOmie.Recurso.COMPLETA,
                    "periodo": SincronizacaoOmie.Periodo.TUDO,
                },
                {
                    "horario": segundo,
                    "recurso": SincronizacaoOmie.Recurso.FINANCEIRO,
                    "periodo": SincronizacaoOmie.Periodo.ANO_ATUAL,
                },
                {
                    "horario": terceiro,
                    "recurso": SincronizacaoOmie.Recurso.COMERCIAL,
                    "periodo": SincronizacaoOmie.Periodo.ANO_ATUAL,
                },
            ],
        )
        SincronizacaoOmie.objects.create(
            empresa=self.empresa,
            status=SincronizacaoOmie.Status.EM_ANDAMENTO,
            mensagem="Sincronizacao anterior em andamento.",
        )

        call_command("executar_sincronizacoes_agendadas", stdout=StringIO())

        sincronizacoes = SincronizacaoOmie.objects.filter(
            agendamento=agendamento,
        ).order_by("agendada_para")
        self.assertEqual(sincronizacoes.count(), 3)
        self.assertEqual(
            [item.recurso for item in sincronizacoes],
            [
                SincronizacaoOmie.Recurso.COMPLETA,
                SincronizacaoOmie.Recurso.FINANCEIRO,
                SincronizacaoOmie.Recurso.COMERCIAL,
            ],
        )
        self.assertEqual(executar_mock.call_count, 3)

    @patch("apps.empresas.omie.urlopen")
    def test_consultas_novas_usam_os_contratos_da_omie(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value.read.return_value = (
            b'{"pagina": 1, "total_de_paginas": 1, "total_de_registros": 0}'
        )

        consultar_tipos_conta_corrente(self.integracao, 2)
        consultar_contas_correntes(self.integracao, 3)
        consultar_contas_pagar(self.integracao, 4)
        consultar_contas_receber(self.integracao, 5)
        consultar_lancamentos_conta_corrente(self.integracao, 6)
        consultar_movimentos_financeiros(self.integracao, 7)
        consultar_pesq_titulos_financeiros(self.integracao, 8)
        consultar_produtos(self.integracao, 9)
        consultar_produtos_fornecedores(self.integracao, 20)
        consultar_locais_estoque(self.integracao, 10)
        consultar_posicoes_estoque(self.integracao, 11)
        consultar_saldos_pendentes_estoque(self.integracao, 12)
        consultar_posicao_estoque(self.integracao, 3293025013, 3036783070)
        consultar_pedidos(self.integracao, 13)
        consultar_pedidos_compra(self.integracao, 14)
        consultar_recebimentos_nfe(self.integracao, 15)
        consultar_servicos(self.integracao, 16)
        consultar_ordens_servico(self.integracao, 17)
        consultar_contratos(self.integracao, 18)
        consultar_vendedores(self.integracao, 19)
        consultar_resumo_financas(self.integracao)
        conta_extrato = ContaCorrenteOmie.objects.create(
            empresa=self.empresa,
            codigo_omie=7090178721,
            codigo_integracao="",
            descricao="Conta extrato",
        )
        consultar_extrato_conta_corrente(
            self.integracao,
            conta_extrato,
            "01/01/2026",
            "23/07/2026",
        )
        consultar_movimento_estoque(self.integracao, 3293025013, 3036783070)

        requisicao_tipos = urlopen_mock.call_args_list[0].args[0]
        payload_tipos = json.loads(requisicao_tipos.data)
        self.assertTrue(requisicao_tipos.full_url.endswith("/geral/tipocc/"))

        self.assertEqual(payload_tipos["call"], "ListarTiposCC")
        self.assertEqual(
            payload_tipos["param"][0],
            {"pagina": 2, "registros_por_pagina": 50},
        )

        requisicao_contas = urlopen_mock.call_args_list[1].args[0]
        payload_contas = json.loads(requisicao_contas.data)
        self.assertEqual(
            requisicao_contas.full_url.split("?")[0].rstrip("/").split("/")[-1],
            "contacorrente",
        )
        self.assertEqual(payload_contas["call"], "ListarContasCorrentes")
        self.assertEqual(
            payload_contas["param"][0],
            {
                "pagina": 3,
                "registros_por_pagina": 100,
                "apenas_importado_api": "N",
            },
        )

        requisicao_contas_pagar = urlopen_mock.call_args_list[2].args[0]
        payload_contas_pagar = json.loads(requisicao_contas_pagar.data)
        self.assertTrue(
            requisicao_contas_pagar.full_url.endswith("/financas/contapagar/")
        )
        self.assertEqual(payload_contas_pagar["call"], "ListarContasPagar")
        self.assertEqual(
            payload_contas_pagar["param"][0],
            {
                "pagina": 4,
                "registros_por_pagina": 20,
                "apenas_importado_api": "N",
            },
        )

        requisicao_contas_receber = urlopen_mock.call_args_list[3].args[0]
        payload_contas_receber = json.loads(requisicao_contas_receber.data)
        self.assertTrue(
            requisicao_contas_receber.full_url.endswith(
                "/financas/contareceber/"
            )
        )
        self.assertEqual(payload_contas_receber["call"], "ListarContasReceber")
        self.assertEqual(
            payload_contas_receber["param"][0],
            {
                "pagina": 5,
                "registros_por_pagina": 20,
                "apenas_importado_api": "N",
            },
        )

        requisicao_lancamentos = urlopen_mock.call_args_list[4].args[0]
        payload_lancamentos = json.loads(requisicao_lancamentos.data)
        self.assertTrue(
            requisicao_lancamentos.full_url.endswith(
                "/financas/contacorrentelancamentos/"
            )
        )
        self.assertEqual(payload_lancamentos["call"], "ListarLancCC")
        self.assertEqual(
            payload_lancamentos["param"][0],
            {
                "nPagina": 6,
                "nRegPorPagina": 20,
            },
        )

        requisicao_movimentos = urlopen_mock.call_args_list[5].args[0]
        payload_movimentos = json.loads(requisicao_movimentos.data)
        self.assertTrue(requisicao_movimentos.full_url.endswith("/financas/mf/"))
        self.assertEqual(payload_movimentos["call"], "ListarMovimentos")
        self.assertEqual(
            payload_movimentos["param"][0],
            {
                "nPagina": 7,
                "nRegPorPagina": 500,
            },
        )

        requisicao_titulos = urlopen_mock.call_args_list[6].args[0]
        payload_titulos = json.loads(requisicao_titulos.data)
        self.assertTrue(
            requisicao_titulos.full_url.endswith("/financas/pesquisartitulos/")
        )
        self.assertEqual(payload_titulos["call"], "PesquisarLancamentos")
        self.assertEqual(
            payload_titulos["param"][0],
            {
                "nPagina": 8,
                "nRegPorPagina": 500,
            },
        )

        requisicao_produtos = urlopen_mock.call_args_list[7].args[0]
        payload_produtos = json.loads(requisicao_produtos.data)
        self.assertTrue(requisicao_produtos.full_url.endswith("/geral/produtos/"))
        self.assertEqual(payload_produtos["call"], "ListarProdutos")
        self.assertEqual(
            payload_produtos["param"][0],
            {
                "pagina": 9,
                "registros_por_pagina": 50,
                "apenas_importado_api": "N",
                "filtrar_apenas_omiepdv": "N",
            },
        )

        requisicao_produtos_fornecedores = urlopen_mock.call_args_list[8].args[0]
        payload_produtos_fornecedores = json.loads(
            requisicao_produtos_fornecedores.data
        )
        self.assertTrue(
            requisicao_produtos_fornecedores.full_url.endswith(
                "/estoque/produtofornecedor/"
            )
        )
        self.assertEqual(
            payload_produtos_fornecedores["call"],
            "ListarProdutoFornecedor",
        )
        self.assertEqual(
            payload_produtos_fornecedores["param"][0],
            {
                "pagina": 20,
                "registros_por_pagina": 10,
            },
        )

        requisicao_locais = urlopen_mock.call_args_list[9].args[0]
        payload_locais = json.loads(requisicao_locais.data)
        self.assertTrue(requisicao_locais.full_url.endswith("/estoque/local/"))
        self.assertEqual(payload_locais["call"], "ListarLocaisEstoque")
        self.assertEqual(
            payload_locais["param"][0],
            {
                "nPagina": 10,
                "nRegPorPagina": 50,
            },
        )

        requisicao_posicoes = urlopen_mock.call_args_list[10].args[0]
        payload_posicoes = json.loads(requisicao_posicoes.data)
        self.assertTrue(requisicao_posicoes.full_url.endswith("/estoque/consulta/"))
        self.assertEqual(payload_posicoes["call"], "ListarPosEstoque")
        self.assertTrue(payload_posicoes["param"][0].pop("dDataPosicao"))
        self.assertEqual(
            payload_posicoes["param"][0],
            {
                "nPagina": 11,
                "nRegPorPagina": 50,
                "cExibeTodos": "N",
                "codigo_local_estoque": 0,
            },
        )

        requisicao_saldos_pendentes = urlopen_mock.call_args_list[11].args[0]
        payload_saldos_pendentes = json.loads(requisicao_saldos_pendentes.data)
        self.assertTrue(
            requisicao_saldos_pendentes.full_url.endswith("/estoque/consulta/")
        )
        self.assertEqual(payload_saldos_pendentes["call"], "ListarSaldoPendente")
        self.assertEqual(
            payload_saldos_pendentes["param"][0],
            {
                "pagina": 12,
                "registros_por_pagina": 50,
                "codigo_local_estoque": 0,
                "id_prod": 0,
                "tipo": "TODOS",
            },
        )

        requisicao_posicao = urlopen_mock.call_args_list[12].args[0]
        payload_posicao = json.loads(requisicao_posicao.data)
        self.assertTrue(requisicao_posicao.full_url.endswith("/estoque/consulta/"))
        self.assertEqual(payload_posicao["call"], "PosicaoEstoque")
        self.assertTrue(payload_posicao["param"][0].pop("data"))
        self.assertEqual(
            payload_posicao["param"][0],
            {
                "codigo_local_estoque": 3036783070,
                "id_prod": 3293025013,
                "cod_int": "",
                "apenas_saldo": "N",
            },
        )

        requisicao_movimento_estoque = urlopen_mock.call_args_list[-1].args[0]
        payload_movimento_estoque = json.loads(requisicao_movimento_estoque.data)
        self.assertTrue(
            requisicao_movimento_estoque.full_url.endswith("/estoque/consulta/")
        )
        self.assertEqual(payload_movimento_estoque["call"], "MovimentoEstoque")
        self.assertTrue(payload_movimento_estoque["param"][0].pop("dataInicial"))
        self.assertTrue(payload_movimento_estoque["param"][0].pop("dataFinal"))
        self.assertEqual(
            payload_movimento_estoque["param"][0],
            {
                "codigo_local_estoque": 3036783070,
                "id_prod": 3293025013,
                "cod_int": "",
            },
        )

        requisicao_pedidos = urlopen_mock.call_args_list[13].args[0]
        payload_pedidos = json.loads(requisicao_pedidos.data)
        self.assertTrue(requisicao_pedidos.full_url.endswith("/produtos/pedido/"))
        self.assertEqual(payload_pedidos["call"], "ListarPedidos")
        self.assertEqual(
            payload_pedidos["param"][0],
            {
                "pagina": 13,
                "registros_por_pagina": 100,
                "apenas_importado_api": "N",
            },
        )

        requisicao_pedidos_compra = urlopen_mock.call_args_list[14].args[0]
        payload_pedidos_compra = json.loads(requisicao_pedidos_compra.data)
        self.assertTrue(
            requisicao_pedidos_compra.full_url.endswith(
                "/produtos/pedidocompra/"
            )
        )
        self.assertEqual(payload_pedidos_compra["call"], "PesquisarPedCompra")
        self.assertEqual(
            payload_pedidos_compra["param"][0],
            {
                "nPagina": 14,
                "nRegsPorPagina": 100,
                "lApenasImportadoApi": "F",
                "lExibirPedidosPendentes": "T",
                "lExibirPedidosFaturados": "T",
                "lExibirPedidosRecebidos": "T",
                "lExibirPedidosCancelados": "F",
                "lExibirPedidosEncerrados": "F",
                "lExibirPedidosRecParciais": "T",
                "lExibirPedidosFatParciais": "T",
                "dDataInicial": "01/01/2026",
                "dDataFinal": "31/12/2026",
                "lApenasAlterados": "F",
            },
        )

        requisicao_recebimentos = urlopen_mock.call_args_list[15].args[0]
        payload_recebimentos = json.loads(requisicao_recebimentos.data)
        self.assertTrue(
            requisicao_recebimentos.full_url.endswith(
                "/produtos/recebimentonfe/"
            )
        )
        self.assertEqual(payload_recebimentos["call"], "ListarRecebimentos")
        self.assertEqual(
            payload_recebimentos["param"][0],
            {
                "nPagina": 15,
            },
        )

        requisicao_servicos = urlopen_mock.call_args_list[16].args[0]
        payload_servicos = json.loads(requisicao_servicos.data)
        self.assertTrue(requisicao_servicos.full_url.endswith("/servicos/servico/"))
        self.assertEqual(payload_servicos["call"], "ListarCadastroServico")
        self.assertEqual(
            payload_servicos["param"][0],
            {
                "nPagina": 16,
                "nRegPorPagina": 20,
            },
        )

        requisicao_os = urlopen_mock.call_args_list[17].args[0]
        payload_os = json.loads(requisicao_os.data)
        self.assertTrue(requisicao_os.full_url.endswith("/servicos/os/"))
        self.assertEqual(payload_os["call"], "ListarOS")
        self.assertEqual(
            payload_os["param"][0],
            {
                "pagina": 17,
                "registros_por_pagina": 50,
                "apenas_importado_api": "N",
            },
        )

        requisicao_contratos = urlopen_mock.call_args_list[18].args[0]
        payload_contratos = json.loads(requisicao_contratos.data)
        self.assertTrue(
            requisicao_contratos.full_url.endswith("/servicos/contrato/")
        )
        self.assertEqual(payload_contratos["call"], "ListarContratos")
        self.assertEqual(
            payload_contratos["param"][0],
            {
                "pagina": 18,
                "registros_por_pagina": 50,
                "apenas_importado_api": "N",
            },
        )

        requisicao_vendedores = urlopen_mock.call_args_list[19].args[0]
        payload_vendedores = json.loads(requisicao_vendedores.data)
        self.assertTrue(requisicao_vendedores.full_url.endswith("/geral/vendedores/"))
        self.assertEqual(payload_vendedores["call"], "ListarVendedores")
        self.assertEqual(
            payload_vendedores["param"][0],
            {
                "pagina": 19,
                "registros_por_pagina": 100,
                "apenas_importado_api": "N",
            },
        )
        requisicao_resumo = urlopen_mock.call_args_list[20].args[0]
        payload_resumo = json.loads(requisicao_resumo.data)
        self.assertTrue(requisicao_resumo.full_url.endswith("/financas/resumo/"))
        self.assertEqual(payload_resumo["call"], "ObterResumoFinancas")
        self.assertTrue(payload_resumo["param"][0].pop("dDia"))
        self.assertEqual(
            payload_resumo["param"][0],
            {
                "lApenasResumo": True,
            },
        )
        requisicao_extrato = urlopen_mock.call_args_list[21].args[0]
        payload_extrato = json.loads(requisicao_extrato.data)
        self.assertTrue(requisicao_extrato.full_url.endswith("/financas/extrato/"))
        self.assertEqual(payload_extrato["call"], "ListarExtrato")
        self.assertEqual(
            payload_extrato["param"][0],
            {
                "nCodCC": 7090178721,
                "cCodIntCC": "",
                "dPeriodoInicial": "01/01/2026",
                "dPeriodoFinal": "23/07/2026",
                "cExibirApenasSaldo": "S",
            },
        )

    @override_settings(OMIE_API_RETRIES=2, OMIE_API_RETRY_DELAY=0)
    @patch("apps.empresas.omie.urlopen")
    def test_consulta_omie_tenta_novamente_quando_a_leitura_expira(self, urlopen_mock):
        resposta = urlopen_mock.return_value
        resposta.__enter__.return_value.read.return_value = (
            b'{"pagina": 1, "total_de_paginas": 1, "total_de_registros": 0}'
        )
        urlopen_mock.side_effect = [URLError("The read operation timed out"), resposta]

        dados = consultar_clientes(self.integracao, 1)

        self.assertEqual(dados["pagina"], 1)
        self.assertEqual(urlopen_mock.call_count, 2)

    @patch("apps.empresas.omie.urlopen")
    def test_consulta_recebimentos_nfe_busca_detalhe_por_id(self, urlopen_mock):
        resposta_lista = urlopen_mock.return_value
        resposta_lista.__enter__.return_value.read.side_effect = [
            json.dumps(
                {
                    "nPagina": 1,
                    "nTotPaginas": 1,
                    "nTotRegistros": 1,
                    "recebimentos": [
                        {
                            "cabec": {
                                "nIdReceb": 987,
                                "cNumeroNFe": "000271503",
                            },
                            "infoAdicionais": {"dRegistro": "12/08/2026"},
                        }
                    ],
                }
            ).encode("utf-8"),
            json.dumps(
                {
                    "cabec": {"nIdReceb": 987},
                    "itensRecebimento": [
                        {
                            "itensCabec": {
                                "nSequencia": 1,
                                "cCodigoProduto": "PRD00159",
                                "nQtdeNFe": 4,
                            }
                        }
                    ],
                }
            ).encode("utf-8"),
        ]

        dados = consultar_recebimentos_nfe(self.integracao, 1)

        self.assertEqual(urlopen_mock.call_count, 2)
        payload_lista = json.loads(urlopen_mock.call_args_list[0].args[0].data)
        payload_detalhe = json.loads(urlopen_mock.call_args_list[1].args[0].data)
        self.assertEqual(payload_lista["call"], "ListarRecebimentos")
        self.assertEqual(payload_lista["param"][0], {"nPagina": 1})
        self.assertEqual(payload_detalhe["call"], "ConsultarRecebimento")
        self.assertEqual(payload_detalhe["param"][0], {"nIdReceb": 987})
        self.assertEqual(
            dados["recebimentos"][0]["itensRecebimento"][0]["itensCabec"][
                "cCodigoProduto"
            ],
            "PRD00159",
        )
        self.assertEqual(
            dados["recebimentos"][0]["infoAdicionais"]["dRegistro"],
            "12/08/2026",
        )

    @override_settings(OMIE_API_RETRIES=2)
    @patch("apps.empresas.omie.time.sleep")
    @patch("apps.empresas.omie.urlopen")
    def test_consulta_omie_tenta_novamente_quando_consumo_e_redundante(
        self,
        urlopen_mock,
        sleep_mock,
    ):
        resposta = urlopen_mock.return_value
        resposta.__enter__.return_value.read.return_value = (
            b'{"pagina": 1, "total_de_paginas": 1, "total_de_registros": 0}'
        )
        erro_redundante = HTTPError(
            "https://app.omie.com.br/api/v1/geral/clientes/",
            500,
            "Internal Server Error",
            hdrs=None,
            fp=BytesIO(
                b'{"faultstring": "ERROR: Consumo redundante detectado. '
                b'Aguarde 55 segundos para tentar novamente (REDUNDANT)."}'
            ),
        )
        urlopen_mock.side_effect = [erro_redundante, resposta]

        dados = consultar_clientes(self.integracao, 1)

        self.assertEqual(dados["pagina"], 1)
        self.assertEqual(urlopen_mock.call_count, 2)
        sleep_mock.assert_called_once_with(60)

    @override_settings(OMIE_API_RETRIES=2, OMIE_API_RATE_LIMIT_DELAY=65)
    @patch("apps.empresas.omie.time.sleep")
    @patch("apps.empresas.omie.urlopen")
    def test_consulta_omie_tenta_novamente_quando_limite_de_requisicoes(
        self,
        urlopen_mock,
        sleep_mock,
    ):
        resposta = urlopen_mock.return_value
        resposta.__enter__.return_value.read.return_value = (
            b'{"pagina": 1, "total_de_paginas": 1, "total_de_registros": 0}'
        )
        erro_limite = HTTPError(
            "https://app.omie.com.br/api/v1/geral/clientes/",
            429,
            "Too Many Requests",
            hdrs=None,
            fp=BytesIO(
                b'{"faultstring": "Aplicativo em avaliacao com limite de '
                b'60 requisicoes por minuto atingido."}'
            ),
        )
        urlopen_mock.side_effect = [erro_limite, resposta]

        dados = consultar_clientes(self.integracao, 1)

        self.assertEqual(dados["pagina"], 1)
        self.assertEqual(urlopen_mock.call_count, 2)
        sleep_mock.assert_called_once_with(65)

    @override_settings(OMIE_API_RETRIES=2)
    @patch("apps.empresas.omie.urlopen")
    def test_consulta_omie_preserva_detalhe_de_http_error(self, urlopen_mock):
        erro_omie = HTTPError(
            "https://app.omie.com.br/api/v1/geral/clientes/",
            500,
            "Internal Server Error",
            hdrs=None,
            fp=BytesIO(b'{"faultstring": "Credenciais invalidas."}'),
        )
        urlopen_mock.side_effect = erro_omie

        with self.assertRaisesMessage(
            OmieAPIError,
            "OMIE respondeu HTTP 500: Credenciais invalidas.",
        ):
            consultar_clientes(self.integracao, 1)

    @override_settings(OMIE_API_RETRIES=2)
    @patch("apps.empresas.omie.urlopen")
    def test_consulta_omie_trata_pagina_sem_registros_como_lista_vazia(
        self,
        urlopen_mock,
    ):
        erro_sem_registros = HTTPError(
            "https://app.omie.com.br/api/v1/geral/clientes/",
            500,
            "Internal Server Error",
            hdrs=None,
            fp=BytesIO(
                b'{"faultstring": "ERROR: Nao existem registros para a pagina [1]!"}'
            ),
        )
        urlopen_mock.side_effect = erro_sem_registros

        dados = consultar_clientes(self.integracao, 1)

        self.assertEqual(dados["pagina"], 1)
        self.assertEqual(dados["total_de_paginas"], 1)
        self.assertEqual(dados["total_de_registros"], 0)
        self.assertEqual(dados.get("clientes_cadastro", []), [])
        self.assertEqual(urlopen_mock.call_count, 1)

    def test_salva_categoria_omie_com_codigo_maior_que_vinte_caracteres(self):
        codigo = "1.02.03.04.05.06.07.08.09"
        categoria_superior = "1.02.03.04.05.06.07"
        tag_conta_contabil = "TAG-CONTABIL-COM-MAIS-DE-VINTE-CARACTERES"

        processados = _salvar_categorias(
            self.empresa,
            [
                {
                    "codigo": codigo,
                    "categoria_superior": categoria_superior,
                    "descricao": "Categoria longa",
                    "tag_conta_contabil": tag_conta_contabil,
                }
            ],
        )

        categoria = CategoriaOmie.objects.get(empresa=self.empresa, codigo=codigo)
        self.assertEqual(processados, 1)
        self.assertEqual(categoria.categoria_superior, categoria_superior)
        self.assertEqual(categoria.tag_conta_contabil, tag_conta_contabil)

    def test_salva_pedido_de_compra_omie_com_itens(self):
        fornecedor = CadastroOmie.objects.create(
            empresa=self.empresa,
            codigo_cliente_omie=7232170609,
            tipo=CadastroOmie.Tipo.FORNECEDOR,
            razao_social="Fornecedor compra",
        )
        categoria = CategoriaOmie.objects.create(
            empresa=self.empresa,
            codigo="2.01.01",
            descricao="Compras",
        )
        conta = ContaCorrenteOmie.objects.create(
            empresa=self.empresa,
            codigo_omie=6904753294,
            codigo_integracao="",
            descricao="Conta compras",
        )
        produto = ProdutoOmie.objects.create(
            empresa=self.empresa,
            codigo_produto=7186847863,
            codigo="PRD00159",
            descricao="Fonte 12V3A",
        )

        processados = _salvar_pedidos_compra(
            self.empresa,
            [
                {
                    "cabecalho_consulta": {
                        "cCodCateg": "2.01.01",
                        "cCodIntFor": "",
                        "cCodIntPed": "",
                        "cCodParc": "A15",
                        "cContato": "ALEX",
                        "cContrato": "",
                        "cEtapa": "15",
                        "cIncHora": "15:30:16",
                        "cNumPedido": "",
                        "cNumero": "119",
                        "cObs": "FAVOR COLOCAR O NUMERO DO PEDIDO DE COMPRA NA NOTA FISCAL.",
                        "cObsInt": "",
                        "dDtPrevisao": "11/08/2026",
                        "dIncData": "04/08/2026",
                        "nCodCC": 6904753294,
                        "nCodCompr": 7225449418,
                        "nCodFor": 7232170609,
                        "nCodIntCC": "",
                        "nCodPed": 7232259056,
                        "nCodProj": 0,
                        "nQtdeParc": 0,
                    },
                    "caracteristicas_consulta": [],
                    "departamentos_consulta": [],
                    "frete_consulta": {
                        "cTpFrete": "9",
                        "nValFrete": 0,
                        "nValOutras": 0,
                        "nValSeguro": 0,
                    },
                    "parcelas_consulta": [
                        {
                            "cTipoDoc": "",
                            "dVencto": "04/08/2026",
                            "nDias": 15,
                            "nParcela": 1,
                            "nPercent": 100,
                            "nValor": 208,
                        }
                    ],
                    "produtos_consulta": [
                        {
                            "cCodCateg": "2.01.01",
                            "cCodIntItem": "",
                            "cDescricao": "Fonte 12V3A para Firewall Fortinet Fortigate 40F Entrada 127V/220V",
                            "cEAN": "",
                            "cNCM": "8504.40.21",
                            "cObs": "FAVOR ENTREGAR NO ENDERECO",
                            "cProduto": "PRD00159",
                            "cUnidade": "UN",
                            "codigo_local_estoque": "6906334225",
                            "nCodItem": 7232360776,
                            "nCodProd": 7186847863,
                            "nDesconto": 0,
                            "nDespesas": 0,
                            "nFrete": 0,
                            "nPesoBruto": 0,
                            "nPesoLiq": 0,
                            "nQtde": 4,
                            "nQtdeRec": 0,
                            "nSeguro": 0,
                            "nValMerc": 208,
                            "nValTot": 208,
                            "nValUnit": 52,
                            "nValorCofins": 0,
                            "nValorIcms": 0,
                            "nValorIpi": 0,
                            "nValorPis": 0,
                            "nValorSt": 0,
                        }
                    ],
                }
            ],
        )

        self.assertEqual(processados, 1)
        pedido = PedidoCompraOmie.objects.get(codigo_pedido=7232259056)
        self.assertEqual(pedido.numero_pedido, "119")
        self.assertEqual(pedido.fornecedor, fornecedor)
        self.assertEqual(pedido.categoria_principal, categoria)
        self.assertEqual(pedido.conta_corrente, conta)
        self.assertEqual(pedido.data_previsao.isoformat(), "2026-08-11")
        self.assertEqual(str(pedido.valor_total_pedido), "208.0000")
        self.assertEqual(pedido.parcelas_consulta[0]["nValor"], 208)
        item = PedidoCompraItemOmie.objects.get(codigo_item=7232360776)
        self.assertEqual(item.pedido, pedido)
        self.assertEqual(item.produto, produto)
        self.assertEqual(item.categoria_principal, categoria)
        self.assertEqual(str(item.quantidade), "4.0000")
        self.assertEqual(str(item.valor_unitario), "52.0000")
        self.assertEqual(str(item.valor_total), "208.0000")

    def test_salva_recebimento_nfe_com_numero_do_pedido_de_compra(self):
        processados = _salvar_recebimentos_nfe(
            self.empresa,
            [
                {
                    "cabec": {
                        "nIdReceb": 987,
                        "cChaveNFe": "35260816685538000117550010001021171367906483",
                        "cEtapa": "40",
                        "cModeloNFe": "55",
                        "cNumeroNFe": "000271503",
                        "cSerieNFe": "1",
                        "dEmissaoNFe": "18/03/2025",
                        "nIdFornecedor": 0,
                        "nValorNFe": 52605,
                    },
                    "infoAdicionais": {
                        "dRegistro": "12/08/2026",
                        "cCategCompra": "2.01.01",
                        "nIdConta": 9559568359,
                    },
                    "infoCadastro": {"dRec": "13/08/2026"},
                    "parcelas": {"cCodParcela": "001", "nQtdParcela": 1},
                    "totais": {"vTotalNFe": 52605, "vTotalProdutos": 52605},
                    "transporte": {"cNomeTransp": "Transportadora"},
                    "itensRecebimento": [
                        {
                            "itensAjustes": {"nQtdeRecebida": 4},
                            "itensCabec": {
                                "nSequencia": 1,
                                "cCodigoProduto": "PRD00159",
                                "cDescricaoProduto": "Fonte 12V3A",
                                "nIdPedido": 7232259056,
                                "nIdItPedido": 7232360776,
                                "nQtdeNFe": 4,
                                "nPrecoUnit": 52,
                                "vTotalItem": 208,
                            },
                            "itensInfoAdic": {
                                "nNumPedCompra": "119",
                            },
                        }
                    ],
                }
            ],
        )

        self.assertEqual(processados, 1)
        recebimento = RecebimentoNfeOmie.objects.get(codigo_recebimento=987)
        self.assertEqual(recebimento.chave_nfe, "35260816685538000117550010001021171367906483")
        self.assertEqual(recebimento.etapa, "40")
        self.assertEqual(recebimento.numero_nfe, "000271503")
        self.assertEqual(recebimento.data_emissao_nfe.isoformat(), "2025-03-18")
        self.assertEqual(recebimento.data_registro.isoformat(), "2026-08-12")
        self.assertEqual(str(recebimento.valor_nfe), "52605.0000")
        self.assertEqual(recebimento.categoria_compra, "2.01.01")
        self.assertEqual(recebimento.codigo_conta, 9559568359)
        item = RecebimentoNfeItemOmie.objects.get(
            codigo_recebimento=987,
            sequencia=1,
        )
        self.assertEqual(item.recebimento, recebimento)
        self.assertEqual(item.numero_pedido_compra, "119")
        self.assertEqual(item.codigo_produto_texto, "PRD00159")
        self.assertEqual(item.data_recebimento.isoformat(), "2026-08-13")
        self.assertEqual(str(item.quantidade_nfe), "4.0000")
        self.assertEqual(str(item.quantidade_recebida), "4.0000")
        self.assertEqual(str(item.preco_unitario), "52.0000")

    @patch("apps.empresas.omie.urlopen")
    def test_consultas_comerciais_enviam_filtro_de_periodo(self, urlopen_mock):
        urlopen_mock.return_value.__enter__.return_value.read.return_value = (
            b'{"pagina": 1, "total_de_paginas": 1, "total_de_registros": 0}'
        )
        inicio = date(2026, 9, 1)
        fim = date(2026, 9, 23)

        consultar_pedidos(self.integracao, 1, inicio=inicio, fim=fim)
        payload_pedidos = json.loads(urlopen_mock.call_args.args[0].data)["param"][0]
        self.assertEqual(payload_pedidos["filtrar_por_data_de"], "01/09/2026")
        self.assertEqual(payload_pedidos["filtrar_por_data_ate"], "23/09/2026")
        self.assertNotIn("filtrar_apenas_inclusao", payload_pedidos)
        self.assertNotIn("filtrar_apenas_alteracao", payload_pedidos)

        consultar_ordens_servico(self.integracao, 1, inicio=inicio, fim=fim)
        payload_os = json.loads(urlopen_mock.call_args.args[0].data)["param"][0]
        self.assertEqual(payload_os["filtrar_por_data_de"], "01/09/2026")
        self.assertEqual(payload_os["filtrar_por_data_ate"], "23/09/2026")
        self.assertNotIn("filtrar_apenas_inclusao", payload_os)
        self.assertNotIn("filtrar_apenas_alteracao", payload_os)

        consultar_contratos(self.integracao, 1, inicio=inicio, fim=fim)
        payload_contratos = json.loads(urlopen_mock.call_args.args[0].data)["param"][0]
        self.assertEqual(payload_contratos["filtrar_por_data_de"], "01/09/2026")
        self.assertEqual(payload_contratos["filtrar_por_data_ate"], "23/09/2026")
        self.assertNotIn("filtrar_apenas_inclusao", payload_contratos)
        self.assertNotIn("filtrar_apenas_alteracao", payload_contratos)

        consultar_nfses(self.integracao, 1, inicio=inicio, fim=fim)
        payload_nfses = json.loads(urlopen_mock.call_args.args[0].data)["param"][0]
        self.assertEqual(payload_nfses["dEmiInicial"], "01/09/2026")
        self.assertEqual(payload_nfses["dEmiFinal"], "23/09/2026")
        self.assertEqual(payload_nfses["hEmiInicial"], "00:00:00")
        self.assertEqual(payload_nfses["hEmiFinal"], "23:59:59")

    def test_sincronizacao_ignora_pedidos_com_conta_corrente_ausente_no_omie(self):
        respostas_vazias = {
            "consultar_clientes": {"total_de_paginas": 1, "total_de_registros": 0, "clientes_cadastro": []},
            "consultar_projetos": {"total_de_paginas": 1, "total_de_registros": 0, "cadastro": []},
            "consultar_departamentos": {"total_de_paginas": 1, "total_de_registros": 0, "departamentos": []},
            "consultar_vendedores": {"total_de_paginas": 1, "total_de_registros": 0, "cadastro": []},
            "consultar_produtos": {"total_de_paginas": 1, "total_de_registros": 0, "produto_servico_cadastro": []},
            "consultar_produtos_fornecedores": {"nTotPaginas": 1, "nTotRegistros": 0, "cadastros": []},
            "consultar_locais_estoque": {"nTotPaginas": 1, "nTotRegistros": 0, "locaisEncontrados": []},
            "consultar_posicoes_estoque": {"nTotPaginas": 1, "nTotRegistros": 0, "produtos": []},
            "consultar_saldos_pendentes_estoque": {"total_de_paginas": 1, "total_de_registros": 0, "saldo_pendente_lista": []},
            "consultar_pedidos_compra": {"nTotPaginas": 1, "nTotRegistros": 0, "pedidos_pesquisa": []},
            "consultar_recebimentos_nfe": {"nTotPaginas": 1, "nTotRegistros": 0, "recebimentos": []},
            "consultar_categorias": {"total_de_paginas": 1, "total_de_registros": 0, "categoria_cadastro": []},
            "consultar_servicos": {"nTotPaginas": 1, "nTotRegistros": 0, "cadastros": []},
            "consultar_tipos_conta_corrente": {"total_de_paginas": 1, "total_de_registros": 0, "cadastros": []},
            "consultar_contas_correntes": {"total_de_paginas": 1, "total_de_registros": 0, "ListarContasCorrentes": []},
            "consultar_contratos": {"total_de_paginas": 1, "total_de_registros": 0, "contratoCadastro": []},
            "consultar_ordens_servico": {"total_de_paginas": 1, "total_de_registros": 0, "osCadastro": []},
            "consultar_nfses": {"nTotPaginas": 1, "nTotRegistros": 0, "nfseEncontradas": []},
            "consultar_contas_pagar": {"total_de_paginas": 1, "total_de_registros": 0, "conta_pagar_cadastro": []},
            "consultar_contas_receber": {"total_de_paginas": 1, "total_de_registros": 0, "conta_receber_cadastro": []},
            "consultar_movimentos_financeiros": {"nTotPaginas": 1, "nTotRegistros": 0, "movimentos": []},
            "consultar_pesq_titulos_financeiros": {"nTotPaginas": 1, "nTotRegistros": 0, "titulosEncontrados": []},
            "consultar_lancamentos_conta_corrente": {"nTotPaginas": 1, "nTotRegistros": 0, "listaLancamentos": []},
            "consultar_resumo_financas": {},
        }
        patchers = [
            patch(f"apps.empresas.omie.{nome}", return_value=resposta)
            for nome, resposta in respostas_vazias.items()
        ]
        patchers.append(
            patch(
                "apps.empresas.omie.consultar_pedidos",
                side_effect=OmieAPIError(
                    "OMIE respondeu HTTP 500: ERROR: Conta Corrente não cadastrada "
                    "para o Código [9611370589] ! - tag: [nCodCC]"
                ),
            )
        )
        for patcher in patchers:
            patcher.start()
        self.addCleanup(lambda: [patcher.stop() for patcher in patchers])
        pedido_existente = PedidoOmie.objects.create(
            empresa=self.empresa,
            codigo_pedido=9611370589,
            numero_pedido="Pedido com conta ausente",
            ativo_omie=True,
        )
        PedidoOmie.objects.filter(pk=pedido_existente.pk).update(
            ultima_presenca_omie=timezone.now() - timedelta(days=2)
        )
        sincronizacao = SincronizacaoOmie.objects.create(empresa=self.empresa)

        executar_sincronizacao_omie(sincronizacao.pk)

        sincronizacao.refresh_from_db()
        self.assertEqual(sincronizacao.status, SincronizacaoOmie.Status.CONCLUIDA)
        self.assertIn("Pedidos: pagina 1 ignorada", sincronizacao.erro)
        self.assertIn("Conta Corrente", sincronizacao.erro)
        pedido_existente.refresh_from_db()
        self.assertTrue(pedido_existente.ativo_omie)

    def test_compras_atualiza_posicoes_e_cmc_sem_consultar_movimentos(self):
        nomes = (
            "clientes", "departamentos", "produtos", "produtos_fornecedores",
            "locais_estoque", "posicoes_estoque", "categorias", "pedidos_compra", "recebimentos_nfe",
        )
        mocks = {}
        for nome in nomes:
            patcher = patch(f"apps.empresas.omie.consultar_{nome}", return_value={})
            mocks[nome] = patcher.start()
            self.addCleanup(patcher.stop)
        mocks["produtos"].return_value = {
            "produto_servico_cadastro": [{"codigo_produto": 123, "codigo": "PRD123", "descricao": "Produto CMC"}],
        }
        mocks["locais_estoque"].return_value = {
            "locaisEncontrados": [{"codigo_local_estoque": 1, "descricao": "Padrao"}],
        }
        mocks["posicoes_estoque"].return_value = {
            "nTotPaginas": 1, "nTotRegistros": 1,
            "produtos": [{"nCodProd": 123, "codigo_local_estoque": 1, "cCodigo": "PRD123", "nSaldo": 100, "nCMC": 98}],
        }
        with patch("apps.empresas.omie._sincronizar_movimentos_estoque") as movimentos:
            for origem in (SincronizacaoOmie.Origem.MANUAL, SincronizacaoOmie.Origem.AGENDADA):
                with self.subTest(origem=origem):
                    sincronizacao = SincronizacaoOmie.objects.create(
                        empresa=self.empresa, recurso=SincronizacaoOmie.Recurso.COMPRAS,
                        periodo=SincronizacaoOmie.Periodo.MES_ATUAL, origem=origem,
                    )
                    executar_sincronizacao_omie(sincronizacao.pk)
                    sincronizacao.refresh_from_db()
                    self.assertEqual(sincronizacao.status, SincronizacaoOmie.Status.CONCLUIDA, sincronizacao.erro)
                    posicao = PosicaoEstoqueOmie.objects.get(empresa=self.empresa, codigo_produto=123)
                    self.assertEqual(posicao.cmc, Decimal("98"))
                    self.assertEqual(posicao.saldo, Decimal("100"))
                    self.assertEqual(posicao.produto.codigo_produto, 123)
                    self.assertEqual(posicao.local_estoque.codigo_local_estoque, 1)
            movimentos.assert_not_called()
        self.assertEqual(mocks["posicoes_estoque"].call_count, 2)

    @override_settings(OMIE_SYNC_SAFETY_DAYS=0)
    def test_sincronizacao_comercial_mes_atual_filtra_lancamentos_por_periodo(self):
        respostas_vazias = {
            "consultar_clientes": {"total_de_paginas": 1, "total_de_registros": 0, "clientes_cadastro": []},
            "consultar_projetos": {"total_de_paginas": 1, "total_de_registros": 0, "cadastro": []},
            "consultar_departamentos": {"total_de_paginas": 1, "total_de_registros": 0, "departamentos": []},
            "consultar_vendedores": {"total_de_paginas": 1, "total_de_registros": 0, "cadastro": []},
            "consultar_produtos": {"total_de_paginas": 1, "total_de_registros": 0, "produto_servico_cadastro": []},
            "consultar_categorias": {"total_de_paginas": 1, "total_de_registros": 0, "categoria_cadastro": []},
            "consultar_servicos": {"nTotPaginas": 1, "nTotRegistros": 0, "cadastros": []},
            "consultar_contratos": {"total_de_paginas": 1, "total_de_registros": 0, "contratoCadastro": []},
            "consultar_ordens_servico": {"total_de_paginas": 1, "total_de_registros": 0, "osCadastro": []},
            "consultar_nfses": {"nTotPaginas": 1, "nTotRegistros": 0, "nfseEncontradas": []},
            "consultar_pedidos": {"total_de_paginas": 1, "total_de_registros": 0, "pedido_venda_produto": []},
        }
        patchers = {
            nome: patch(f"apps.empresas.omie.{nome}", return_value=resposta)
            for nome, resposta in respostas_vazias.items()
        }
        mocks = {nome: patcher.start() for nome, patcher in patchers.items()}
        self.addCleanup(lambda: [patcher.stop() for patcher in patchers.values()])

        with patch("apps.empresas.omie.timezone.localdate", return_value=date(2026, 9, 23)), patch(
            "apps.empresas.omie._desativar_registros_ausentes_na_omie",
            return_value=0,
        ) as desativar_mock:
            sincronizacao = SincronizacaoOmie.objects.create(
                empresa=self.empresa,
                recurso=SincronizacaoOmie.Recurso.COMERCIAL,
                periodo=SincronizacaoOmie.Periodo.MES_ATUAL,
            )

            executar_sincronizacao_omie(sincronizacao.pk)

        inicio = date(2026, 9, 1)
        fim = date(2026, 9, 23)
        for nome in (
            "consultar_contratos",
            "consultar_ordens_servico",
            "consultar_pedidos",
            "consultar_clientes",
            "consultar_projetos",
            "consultar_produtos",
            "consultar_vendedores",
            "consultar_servicos",
        ):
            self.assertEqual(mocks[nome].call_args.kwargs["inicio"], inicio)
            self.assertEqual(mocks[nome].call_args.kwargs["fim"], fim)

        self.assertNotIn("inicio", mocks["consultar_nfses"].call_args.kwargs)
        modelos_desativados = [chamada.args[0] for chamada in desativar_mock.call_args_list]
        self.assertNotIn(PedidoOmie, modelos_desativados)
        self.assertNotIn(OrdemServicoOmie, modelos_desativados)
        self.assertIn(NfseOmie, modelos_desativados)
        self.assertNotIn(ProdutoOmie, modelos_desativados)
        self.assertNotIn(CadastroOmie, modelos_desativados)
        self.assertNotIn(ContratoOmie, modelos_desativados)

    @patch("apps.empresas.omie.consultar_movimento_estoque")
    @patch("apps.empresas.omie.consultar_extrato_conta_corrente")
    @patch("apps.empresas.omie.consultar_resumo_financas")
    @patch("apps.empresas.omie.consultar_contratos")
    @patch("apps.empresas.omie.consultar_nfses")
    @patch("apps.empresas.omie.consultar_ordens_servico")
    @patch("apps.empresas.omie.consultar_servicos")
    @patch("apps.empresas.omie.consultar_recebimentos_nfe")
    @patch("apps.empresas.omie.consultar_pedidos_compra")
    @patch("apps.empresas.omie.consultar_pedidos")
    @patch("apps.empresas.omie.consultar_saldos_pendentes_estoque")
    @patch("apps.empresas.omie.consultar_posicoes_estoque")
    @patch("apps.empresas.omie.consultar_locais_estoque")
    @patch("apps.empresas.omie.consultar_produtos_fornecedores")
    @patch("apps.empresas.omie.consultar_produtos")
    @patch("apps.empresas.omie.consultar_pesq_titulos_financeiros")
    @patch("apps.empresas.omie.consultar_lancamentos_conta_corrente")
    @patch("apps.empresas.omie.consultar_movimentos_financeiros")
    @patch("apps.empresas.omie.consultar_contas_receber")
    @patch("apps.empresas.omie.consultar_contas_pagar")
    @patch("apps.empresas.omie.consultar_contas_correntes")
    @patch("apps.empresas.omie.consultar_tipos_conta_corrente")
    @patch("apps.empresas.omie.consultar_categorias")
    @patch("apps.empresas.omie.consultar_vendedores")
    @patch("apps.empresas.omie.consultar_departamentos")
    @patch("apps.empresas.omie.consultar_projetos")
    @patch("apps.empresas.omie.consultar_clientes")
    def test_importa_dados_omie_incluindo_contas_correntes(
        self,
        consultar_clientes_mock,
        consultar_projetos_mock,
        consultar_departamentos_mock,
        consultar_vendedores_mock,
        consultar_categorias_mock,
        consultar_tipos_conta_corrente_mock,
        consultar_contas_correntes_mock,
        consultar_contas_pagar_mock,
        consultar_contas_receber_mock,
        consultar_movimentos_financeiros_mock,
        consultar_lancamentos_conta_corrente_mock,
        consultar_pesq_titulos_financeiros_mock,
        consultar_produtos_mock,
        consultar_produtos_fornecedores_mock,
        consultar_locais_estoque_mock,
        consultar_posicoes_estoque_mock,
        consultar_saldos_pendentes_estoque_mock,
        consultar_pedidos_mock,
        consultar_pedidos_compra_mock,
        consultar_recebimentos_nfe_mock,
        consultar_servicos_mock,
        consultar_ordens_servico_mock,
        consultar_nfses_mock,
        consultar_contratos_mock,
        consultar_resumo_financas_mock,
        consultar_extrato_conta_corrente_mock,
        consultar_movimento_estoque_mock,
    ):
        consultar_clientes_mock.side_effect = [
            {
                "pagina": 1,
                "total_de_paginas": 2,
                "total_de_registros": 2,
                "clientes_cadastro": [
                    {
                        "codigo_cliente_omie": 101,
                        "razao_social": "Cliente Um Ltda",
                        "nome_fantasia": "Cliente Um",
                        "cnpj_cpf": "00.000.000/0001-11",
                        "pessoa_fisica": "N",
                        "inativo": "N",
                        "tags": [{"tag": "Cliente"}],
                        "dadosBancarios": {"agencia": "1234"},
                    }
                ],
            },
            {
                "pagina": 2,
                "total_de_paginas": 2,
                "total_de_registros": 2,
                "clientes_cadastro": [
                    {
                        "codigo_cliente_omie": 202,
                        "razao_social": "Fornecedor Dois Ltda",
                        "cnpj_cpf": "00.000.000/0001-22",
                        "tags": [{"tag": "Fornecedor"}],
                    }
                ],
            },
        ]
        consultar_projetos_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "cadastro": [
                {
                    "codigo": 303,
                    "codInt": "PROJ-303",
                    "nome": "Projeto 303",
                    "inativo": "N",
                    "info": {"data_alt": "01/04/2025"},
                }
            ],
        }
        consultar_departamentos_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "departamentos": [
                {
                    "codigo": "5476993662",
                    "descricao": "Hinfoluz",
                    "estrutura": "001.001.001",
                    "inativo": "N",
                    "nivel_totalizador": "N",
                }
            ],
        }
        consultar_vendedores_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "cadastro": [
                {
                    "codInt": "CRM Omie",
                    "codigo": 4290841436,
                    "comissao": 0,
                    "email": "",
                    "fatura_pedido": "N",
                    "inativo": "N",
                    "nome": "CRM Omie",
                    "visualiza_pedido": "N",
                }
            ],
        }
        consultar_categorias_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "categoria_cadastro": [
                {
                    "categoria_superior": "0",
                    "codigo": "0.01",
                    "codigo_dre": "",
                    "conta_despesa": "N",
                    "conta_inativa": "N",
                    "conta_receita": "N",
                    "dadosDRE": {},
                    "definida_pelo_usuario": "N",
                    "descricao": "Transferência",
                    "descricao_padrao": "Transferência",
                    "id_conta_contabil": "",
                    "nao_exibir": "S",
                    "natureza": "",
                    "tag_conta_contabil": "",
                    "tipo_categoria": "",
                    "totalizadora": "S",
                    "transferencia": "S",
                }
            ],
        }
        consultar_produtos_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "produto_servico_cadastro": [
                {
                    "bloqueado": "N",
                    "bloquear_exclusao": "N",
                    "codInt_familia": "",
                    "codigo": "PRD00041",
                    "codigo_familia": 0,
                    "codigo_produto": 3293025013,
                    "codigo_produto_integracao": "",
                    "descr_detalhada": "",
                    "descricao": "FILME DE POLIETILENO",
                    "descricao_familia": "",
                    "ean": "",
                    "estoque_minimo": 0,
                    "importado_api": "N",
                    "inativo": "N",
                    "info": {
                        "dAlt": "02/07/2021",
                        "dInc": "02/07/2021",
                    },
                    "marca": "",
                    "modelo": "",
                    "ncm": "3915.90.00",
                    "peso_bruto": 0,
                    "peso_liq": 0,
                    "produto_lote": "N",
                    "produto_variacao": "N",
                    "quantidade_estoque": 0,
                    "recomendacoes_fiscais": {
                        "cupom_fiscal": "N",
                        "market_place": "N",
                    },
                    "tipoItem": "99",
                    "unidade": "KG",
                    "valor_unitario": 0,
                }
            ],
        }
        consultar_produtos_fornecedores_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "cadastros": [
                {
                    "cCodIntForn": "",
                    "cCpfCnpj": "06.020.284/0001-64",
                    "cNomeFantasia": "LEVISA",
                    "cRazaoSocial": "LEVISA DESCARTAVEIS LTDA - ME",
                    "nCodForn": 9990499663,
                    "produtos": [
                        {
                            "cCodIntProd": "689072174468342",
                            "cCodigo": "PRD00041",
                            "cDescricao": "FILME DE POLIETILENO",
                            "nCodProd": 3293025013,
                        },
                    ],
                },
            ],
        }
        consultar_locais_estoque_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "locaisEncontrados": [
                {
                    "codigo": "PADRAO",
                    "codigo_local_estoque": 3036783070,
                    "dAlt": "07/07/2024",
                    "dInc": "07/07/2024",
                    "descricao": "Local de Estoque Padrao",
                    "dispConsumoOP": "S",
                    "dispOrdemProducao": "S",
                    "dispRemessa": "S",
                    "dispVenda": "S",
                    "hAlt": "22:54:31",
                    "hInc": "22:54:31",
                    "inativo": "N",
                    "padrao": "S",
                    "tipo": "1",
                    "uAlt": "P000025347",
                    "uInc": "P000025347",
                }
            ],
        }
        consultar_posicoes_estoque_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "produtos": [
                {
                    "cCodInt": "",
                    "cCodigo": "PRD00041",
                    "cDescricao": "FILME DE POLIETILENO",
                    "codigo_local_estoque": 3036783070,
                    "estoque_minimo": 0,
                    "fisico": 10,
                    "nCMC": 1.25,
                    "nCodProd": 3293025013,
                    "nPendente": 2,
                    "nPrecoUnitario": 2.1,
                    "nSaldo": 8,
                    "reservado": 1,
                }
            ],
        }
        consultar_saldos_pendentes_estoque_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "registros": 1,
            "total_de_registros": 1,
            "saldo_pendente_lista": [
                {
                    "codigo_local_estoque": 3036783070,
                    "id_prod": -3293025013,
                    "qtde_entrada": 9950,
                    "qtde_saida": 0,
                }
            ],
        }
        consultar_movimento_estoque_mock.return_value = {
            "codigo_local_estoque": 3036783070,
            "id_prod": 3293025013,
            "cod_int": "",
            "descricao": "FILME DE POLIETILENO",
            "movProduto": [
                {
                    "cancelamento": "N",
                    "codOrigem": "COM",
                    "desOrigem": "Compra de Produto",
                    "devolucao": "N",
                    "dtMov": "19/08/2026",
                    "idAjuste": 0,
                    "idDoc": 10053281731,
                    "idMov": 10053281738,
                    "idRecebimento": 10052679293,
                    "movPeriodo": [
                        {
                            "cmcTotal": 12513.99808,
                            "cmcUnitario": 0.439396,
                            "qtde": 28480,
                            "tipo": "1.Anterior",
                        },
                        {
                            "cmcTotal": 7150.21,
                            "cmcUnitario": 0.715021,
                            "qtde": 10000,
                            "tipo": "2.Entrada",
                        },
                        {
                            "cmcTotal": 0,
                            "cmcUnitario": 0,
                            "qtde": 0,
                            "tipo": "3.Saida",
                        },
                        {
                            "cmcTotal": 27514.00808,
                            "cmcUnitario": 0.715021,
                            "qtde": 38480,
                            "tipo": "4.Atual",
                        },
                    ],
                    "numDoc": "000002692",
                    "numPedido": "Recebimento NF-e 000002692",
                    "operacao": "21",
                }
            ],
        }
        consultar_servicos_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "cadastros": [
                {
                    "cabecalho": {
                        "cCodCateg": "0.01",
                        "cCodLC116": "14.06",
                        "cCodServMun": "1702",
                        "cCodigo": "SRV00001",
                        "cDescricao": "SERVICO DE CALIBRACAO",
                        "cIdTrib": "01",
                        "cTipoDesc": "",
                        "nAliqDesc": 0,
                        "nPrecoUnit": 150,
                        "nValorDesc": 0,
                    },
                    "descricao": {
                        "cDescrCompleta": "SERVICO DE CALIBRACAO",
                    },
                    "impostos": {
                        "cRetCOFINS": "N",
                        "cRetCSLL": "N",
                        "cRetINSS": "N",
                        "cRetIR": "N",
                        "cRetISS": "N",
                        "cRetPIS": "N",
                        "lDeduzISS": False,
                        "nAliqISS": 5,
                    },
                    "info": {
                        "cImpAPI": "N",
                        "dAlt": "30/09/2025",
                        "dInc": "30/09/2025",
                        "inativo": "N",
                    },
                    "intListar": {
                        "cCodIntServ": "",
                        "nCodServ": 4290828325,
                    },
                }
            ],
        }
        consultar_ordens_servico_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "osCadastro": [
                {
                    "Cabecalho": {
                        "cCodIntOS": "",
                        "cCodParc": "000",
                        "cEtapa": "60",
                        "cNumOS": "2",
                        "dDtPrevisao": "23/05/2026",
                        "nCodCli": 101,
                        "nCodOS": 4362685093,
                        "nCodVend": 4290841436,
                        "nQtdeParc": 1,
                        "nValorTotal": 200,
                        "nValorTotalImpRet": 0,
                    },
                    "Departamentos": [],
                    "Email": {
                        "cEnvBoleto": "N",
                        "cEnvLink": "N",
                        "cEnvPix": "N",
                        "cEnvRecibo": "S",
                        "cEnviarPara": "cliente@example.com",
                    },
                    "InfoCadastro": {
                        "cCancelada": "N",
                        "cFaturada": "S",
                        "cOrigem": "CTR",
                        "dDtAlt": "23/05/2026",
                        "dDtFat": "23/05/2026",
                        "dDtInc": "23/05/2026",
                    },
                    "InformacoesAdicionais": {
                        "cCidPrestServ": "ARACOIABA DA SERRA (SP)",
                        "cCodCateg": "0.01",
                        "cNumContrato": "2026/00001",
                        "cNumRecibo": "1",
                        "cUsoConsumo": "N",
                        "nCodCC": 3036783065,
                    },
                    "Observacoes": {},
                    "Parcelas": [
                        {
                            "dDtVenc": "10/06/2026",
                            "nDias": 0,
                            "nParcela": 1,
                            "nPercentual": 100,
                            "nValor": 200,
                        }
                    ],
                    "ServicosPrestados": [
                        {
                            "cCodCategItem": "0.01",
                            "cCodServLC116": "14.06",
                            "cCodServMun": "1702",
                            "cDescServ": "SERVICO DE CALIBRACAO",
                            "cNaoGerarFinanceiro": "N",
                            "cReembolso": "N",
                            "cRetemISS": "",
                            "cTribServ": "01",
                            "impostos": {
                                "cRetemCOFINS": "N",
                                "cRetemCSLL": "N",
                                "cRetemINSS": "N",
                                "cRetemIRRF": "N",
                                "cRetemPIS": "N",
                                "lDeduzISS": False,
                                "nAliqISS": 5,
                                "nBaseISS": 150,
                                "nValorISS": 7.5,
                            },
                            "nAliqDesconto": 0,
                            "nCodServico": 4290828325,
                            "nIdItem": 4362684824,
                            "nQtde": 1,
                            "nSeqItem": 1,
                            "nValUnit": 150,
                            "nValorAcrescimos": 0,
                            "nValorDesconto": 0,
                            "nValorOutrasRetencoes": 0,
                        },
                        {
                            "cCodCategItem": "0.01",
                            "cCodServLC116": "14.06",
                            "cCodServMun": "1702",
                            "cDescServ": "Despesas reembolsaveis",
                            "cNaoGerarFinanceiro": "N",
                            "cReembolso": "S",
                            "cRetemISS": "",
                            "cTribServ": "",
                            "impostos": {
                                "lDeduzISS": False,
                                "nAliqISS": 0,
                                "nBaseISS": 0,
                                "nValorISS": 0,
                            },
                            "nAliqDesconto": 0,
                            "nCodServico": 0,
                            "nIdItem": 4362685095,
                            "nQtde": 1,
                            "nSeqItem": 2,
                            "nValUnit": 50,
                            "nValorAcrescimos": 0,
                            "nValorDesconto": 0,
                            "nValorOutrasRetencoes": 0,
                        },
                    ],
                }
            ],
        }
        consultar_nfses_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "nfseEncontradas": [
                {
                    "Cabecalho": {
                        "nCodNF": 4362686000,
                        "nNumeroNFSe": "22",
                        "cSerieNFSe": "A",
                        "nValorNFSe": 200,
                        "cStatusNFSe": "F",
                        "nCodigoCliente": 101,
                    },
                    "OrdemServico": {
                        "nCodigoOS": 4362685093,
                        "nNumeroOS": "2",
                        "nValorOS": 200,
                    },
                    "RPS": {},
                    "Adicionais": {},
                    "Servicos": [],
                    "Valores": {},
                    "Emissao": {
                        "cDataEmissao": "23/05/2026",
                    },
                }
            ],
        }
        consultar_contratos_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "contratoCadastro": [
                {
                    "cabecalho": {
                        "cCodIntCtr": "",
                        "cCodSit": "10",
                        "cNumCtr": "2026/00001",
                        "cTipoFat": "01",
                        "dVigFinal": "26/05/2029",
                        "dVigInicial": "05/03/2025",
                        "nCodCli": 101,
                        "nCodCtr": 4362684823,
                        "nDiaFat": 1,
                        "nValTotMes": 150,
                    },
                    "departamentos": [],
                    "despesasReembolsaveis": {
                        "cCodCategReemb": "0.01",
                        "despesaReembolsavel": [
                            {
                                "cDescReemb": "motop",
                                "cRecorrenteReemb": "N",
                                "dDataReemb": "23/05/2026",
                                "nCodReemb": 4362684835,
                                "nValorReemb": 50,
                            }
                        ],
                    },
                    "emailCliente": {
                        "cEnviarBoleto": "N",
                        "cEnviarLinkNfse": "N",
                        "cEnviarPix": "N",
                        "cEnviarRecibo": "S",
                    },
                    "infAdic": {
                        "cCidPrestServ": "ARACOIABA DA SERRA (SP)",
                        "cCodCateg": "0.01",
                        "cUsoConsumo": "N",
                        "nCodCC": 3036783065,
                        "nCodProj": 303,
                        "nCodVend": 0,
                    },
                    "itensContrato": [
                        {
                            "itemCabecalho": {
                                "aliqDesconto": 0,
                                "cCodCategItem": "0.01",
                                "cNaoGerarFinanceiro": "N",
                                "cTpDesconto": "",
                                "codItem": 4362684824,
                                "codLC116": "14.06",
                                "codNBS": "",
                                "codServMunic": "1702",
                                "codServico": 4290828325,
                                "natOperacao": "01",
                                "quant": 1,
                                "seq": 1,
                                "valorAcrescimo": 0,
                                "valorDed": 0,
                                "valorDesconto": 0,
                                "valorOutrasRetencoes": 0,
                                "valorTotal": 150,
                                "valorUnit": 150,
                            },
                            "itemDescrServ": {
                                "descrCompleta": "SERVICO DE CALIBRACAO",
                            },
                            "itemImpostos": {
                                "aliqISS": 5,
                                "lDeduzISS": False,
                                "retISS": "N",
                                "valorISS": 7.5,
                            },
                            "itemLeiTranspImp": {},
                        }
                    ],
                    "observacoes": {"cObsContrato": ""},
                    "vencTextos": {
                        "cCodPerRef": "001",
                        "cPostergar": "S",
                        "cProxMes": "S",
                        "cTpVenc": "002",
                        "nDiaFixo": 10,
                        "nDias": 5,
                    },
                }
            ],
        }
        consultar_tipos_conta_corrente_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "cadastros": [
                {
                    "cCodigo": "CX",
                    "cDescricao": "Caixinha",
                    "cGrupo": "CX",
                }
            ],
        }
        consultar_contas_correntes_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "ListarContasCorrentes": [
                {
                    "nCodCC": 3036783065,
                    "cCodCCInt": "CAIXA-01",
                    "tipo_conta_corrente": "CX",
                    "codigo_banco": "999",
                    "descricao": "Caixinha",
                    "codigo_agencia": "",
                    "numero_conta_corrente": "",
                    "saldo_inicial": 125.5,
                    "saldo_data": "08/10/2020",
                    "valor_limite": 500,
                    "nao_fluxo": "N",
                    "nao_resumo": "S",
                    "cobr_sn": "N",
                    "bol_sn": "N",
                    "pix_sn": "S",
                    "importado_api": "N",
                    "bloqueado": "N",
                    "inativo": "N",
                    "observacao": "Conta de caixa",
                }
            ],
        }
        consultar_resumo_financas_mock.return_value = {
            "dDia": "22/07/2026",
            "contaCorrente": {
                "cCor": "808080",
                "cIcone": "f472",
                "vLimiteCredito": 0,
                "vTotal": 219720.53,
            },
        }
        consultar_extrato_conta_corrente_mock.return_value = {
            "nCodCC": 3036783065,
            "nSaldoProvisorio": 9876.54,
        }
        consultar_contas_pagar_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "conta_pagar_cadastro": [
                {
                    "categorias": [
                        {
                            "codigo_categoria": "0.01",
                            "percentual": 100,
                            "valor": 74.89,
                        }
                    ],
                    "cnab_integracao_bancaria": {
                        "codigo_forma_pagamento": "PIX",
                        "pix_qrcode": "000201010212",
                    },
                    "codigo_categoria": "0.01",
                    "codigo_cliente_fornecedor": 202,
                    "codigo_lancamento_integracao": "",
                    "codigo_lancamento_omie": 1344090316,
                    "codigo_projeto": 303,
                    "codigo_tipo_documento": "BOL",
                    "data_emissao": "07/10/2025",
                    "data_entrada": "07/10/2025",
                    "data_previsao": "10/11/2025",
                    "data_vencimento": "04/11/2025",
                    "distribuicao": [],
                    "id_conta_corrente": 3036783065,
                    "id_origem": "APIP",
                    "info": {"cImpAPI": "N"},
                    "numero_documento": "RPS 3071844",
                    "numero_documento_fiscal": "3080816",
                    "numero_parcela": "001/001",
                    "retem_cofins": "N",
                    "retem_csll": "N",
                    "retem_inss": "N",
                    "retem_ir": "N",
                    "retem_iss": "N",
                    "retem_pis": "N",
                    "status_titulo": "ATRASADO",
                    "valor_documento": 74.89,
                }
            ],
        }
        consultar_contas_receber_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "conta_receber_cadastro": [
                {
                    "boleto": {
                        "cGerado": "N",
                        "cNumBancario": "",
                        "cNumBoleto": "",
                        "dDtEmBol": "",
                        "nPerJuros": 0,
                        "nPerMulta": 0,
                    },
                    "categorias": [
                        {
                            "codigo_categoria": "0.01",
                            "percentual": 100,
                            "valor": 500,
                        }
                    ],
                    "chave_nfe": "35201013835876000108550010000000841966893592",
                    "codigo_categoria": "0.01",
                    "codigo_cliente_fornecedor": 101,
                    "codigo_lancamento_integracao": "",
                    "codigo_lancamento_omie": 3037854759,
                    "codigo_projeto": 303,
                    "codigo_tipo_documento": "99999",
                    "data_emissao": "20/10/2020",
                    "data_previsao": "20/10/2020",
                    "data_registro": "20/10/2020",
                    "data_vencimento": "20/10/2020",
                    "distribuicao": [],
                    "id_conta_corrente": 3036783065,
                    "id_origem": "VENR",
                    "info": {"cImpAPI": "N"},
                    "nCodPedido": 3037850626,
                    "numero_documento_fiscal": "00000084",
                    "numero_parcela": "001/001",
                    "numero_pedido": "5",
                    "operacao": "11",
                    "retem_cofins": "N",
                    "retem_csll": "N",
                    "retem_inss": "N",
                    "retem_ir": "N",
                    "retem_iss": "N",
                    "retem_pis": "N",
                    "status_titulo": "CANCELADO",
                    "tipo_agrupamento": "I",
                    "valor_documento": 500,
                }
            ],
        }
        consultar_movimentos_financeiros_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "movimentos": [
                {
                    "detalhes": {
                        "cCPFCNPJCliente": "00.000.000/0002-22",
                        "cCodCateg": "0.01",
                        "cGrupo": "CONTA_A_PAGAR",
                        "cNatureza": "P",
                        "cNumBoleto": "479487196",
                        "cNumParcela": "001/001",
                        "cNumTitulo": "RPS 3071844",
                        "cOrigem": "APIP",
                        "cStatus": "PAGO",
                        "cTipo": "BOL",
                        "dDtEmissao": "07/10/2025",
                        "dDtPagamento": "15/12/2025",
                        "dDtPrevisao": "10/11/2025",
                        "dDtRegistro": "07/10/2025",
                        "dDtVenc": "04/11/2025",
                        "nCodCC": 3036783065,
                        "nCodCliente": 202,
                        "nCodProjeto": 303,
                        "nCodTitRepet": 1344090316,
                        "nCodTitulo": 1344090316,
                        "nValorTitulo": 10000,
                    },
                    "resumo": {
                        "cLiquidado": "N",
                        "nDesconto": 0,
                        "nJuros": 0,
                        "nMulta": 0,
                        "nValAberto": 5000,
                        "nValLiquido": 5000,
                        "nValPago": 5000,
                    },
                }
            ],
        }
        consultar_pesq_titulos_financeiros_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "titulosEncontrados": [
                {
                    "cabecTitulo": {
                        "aCodCateg": [
                            {
                                "cCodCateg": "0.01",
                                "nPerc": 100,
                                "nValor": 10000,
                            }
                        ],
                        "cCPFCNPJCliente": "00.000.000/0002-22",
                        "cCodCateg": "0.01",
                        "cNatureza": "P",
                        "cNumDocFiscal": "NF500013",
                        "cNumTitulo": "RPS 3071844",
                        "cOrigem": "APIP",
                        "cStatus": "PAGO",
                        "cTipo": "BOL",
                        "dDtEmissao": "07/10/2025",
                        "dDtPagamento": "15/12/2025",
                        "dDtPrevisao": "10/11/2025",
                        "dDtRegistro": "07/10/2025",
                        "dDtVenc": "04/11/2025",
                        "nCodCC": 3036783065,
                        "nCodCliente": 202,
                        "nCodTitRepet": 1344090316,
                        "nCodTitulo": 1344090316,
                        "nValorTitulo": 10000,
                        "observacao": "Conta a pagar importada automaticamente.",
                    },
                    "departamentos": [
                        {
                            "cCodDepartamento": "303",
                            "nDistrPercentual": 100,
                            "nDistrValor": 10000,
                        }
                    ],
                    "lancamentos": [
                        {
                            "cNatureza": "P",
                            "dDtLanc": "15/12/2025",
                            "nCodCC": 3036783065,
                            "nCodLanc": 10048833261,
                            "nValLanc": 5000,
                        }
                    ],
                    "resumo": {
                        "cLiquidado": "N",
                        "nDesconto": 0,
                        "nJuros": 0,
                        "nMulta": 0,
                        "nValAberto": 5000,
                        "nValLiquido": 5000,
                        "nValPago": 5000,
                    },
                }
            ],
        }
        consultar_lancamentos_conta_corrente_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 1,
            "nTotRegistros": 1,
            "listaLancamentos": [
                {
                    "cCodIntLanc": "",
                    "cabecalho": {
                        "dDtLanc": "08/04/2026",
                        "nCodCC": 3036783065,
                        "nValorLanc": 2289.5,
                    },
                    "departamentos": [
                        {
                            "cCodDep": "5476993662",
                            "nPerDep": 100,
                            "nValDep": 2289.5,
                        }
                    ],
                    "detalhes": {
                        "aCodCateg": [],
                        "cCodCateg": "0.01",
                        "cNumDoc": "",
                        "cObs": "",
                        "cTipo": "99999",
                        "nCodCliente": 101,
                        "nCodProjeto": 303,
                    },
                    "diversos": {
                        "cHrConc": "",
                        "cIdentLanc": "",
                        "cNatureza": "R",
                        "cOrigem": "BAXR",
                        "cUsConc": "",
                        "dDtConc": "",
                        "nCodComprador": 0,
                        "nCodLancCR": 3037854759,
                        "nCodVendedor": 0,
                    },
                    "info": {
                        "cImpAPI": "N",
                        "dAlt": "17/04/2026",
                        "dInc": "17/04/2026",
                    },
                    "nCodAgrup": 4353703652,
                    "nCodLanc": 4353703652,
                    "transferencia": {"nCodCCDestino": 0},
                }
            ],
        }
        consultar_pedidos_mock.return_value = {
            "pagina": 1,
            "total_de_paginas": 1,
            "total_de_registros": 1,
            "pedido_venda_produto": [
                {
                    "cabecalho": {
                        "bloqueado": "N",
                        "codigo_cenario_impostos": "3037132865",
                        "codigo_cliente": 101,
                        "codigo_empresa": 3036783056,
                        "codigo_parcela": "000",
                        "codigo_pedido": 3037132866,
                        "codigo_pedido_integracao": "",
                        "data_previsao": "14/10/2020",
                        "encerrado": "",
                        "etapa": "60",
                        "importado_api": "",
                        "numero_pedido": "1",
                        "origem_pedido": "",
                        "qtde_parcelas": 0,
                        "quantidade_itens": 1,
                    },
                    "departamentos": [],
                    "det": [
                        {
                            "ide": {
                                "codigo_item": 3037133403,
                                "codigo_item_integracao": "",
                                "simples_nacional": "N",
                            },
                            "imposto": {"icms": {}},
                            "inf_adic": {
                                "codigo_categoria_item": "0.01",
                                "codigo_cenario_impostos_item": "3037132865",
                                "codigo_local_estoque": 3036783070,
                                "nao_gerar_financeiro": "S",
                                "nao_movimentar_estoque": "N",
                                "nao_somar_total": "N",
                            },
                            "produto": {
                                "cfop": "5.102",
                                "codigo": "PRD00041",
                                "codigo_produto": 3293025013,
                                "descricao": "FILME DE POLIETILENO",
                                "ncm": "3915.90.00",
                                "percentual_desconto": 0,
                                "quantidade": 3848,
                                "reservado": "N",
                                "unidade": "KG",
                                "valor_desconto": 0,
                                "valor_mercadoria": 8080.8,
                                "valor_total": 8080.8,
                                "valor_unitario": 2.1,
                            },
                        }
                    ],
                    "exportacao": {"nao_exportacao": "N"},
                    "frete": {
                        "modalidade": "9",
                        "valor_frete": 0,
                        "valor_seguro": 0,
                    },
                    "infoCadastro": {
                        "autorizado": "S",
                        "cImpAPI": "N",
                        "cancelado": "N",
                        "dAlt": "14/10/2020",
                        "dFat": "14/10/2020",
                        "dInc": "14/10/2020",
                        "denegado": "N",
                        "devolvido": "N",
                        "devolvido_parcial": "N",
                        "faturado": "S",
                    },
                    "informacoes_adicionais": {
                        "codProj": 303,
                        "codVend": 0,
                        "codigo_categoria": "0.01",
                        "codigo_conta_corrente": 3036783065,
                        "consumidor_final": "N",
                    },
                    "lista_parcelas": {"parcela": []},
                    "observacoes": {"obs_venda": ""},
                    "total_pedido": {
                        "valor_descontos": 0,
                        "valor_mercadorias": 8080.8,
                        "valor_total_pedido": 8080.8,
                    },
                }
            ],
        }
        consultar_pedidos_compra_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 0,
            "nTotRegistros": 0,
            "pedidos_pesquisa": [],
        }
        consultar_recebimentos_nfe_mock.return_value = {
            "nPagina": 1,
            "nTotPaginas": 1,
            "nRegistros": 0,
            "nTotRegistros": 0,
            "recebimentos": [],
        }
        conta_pagar_obsoleta = ContaPagarOmie.objects.create(
            empresa=self.empresa,
            codigo_lancamento_omie=999001,
            data_previsao=timezone.localdate(),
            data_vencimento=timezone.localdate(),
            valor_documento=100,
            valor_a_pagar=100,
            status_titulo="A VENCER",
            ativo_omie=True,
        )
        ContaPagarOmie.objects.filter(pk=conta_pagar_obsoleta.pk).update(
            ultima_presenca_omie=timezone.now() - timedelta(days=2)
        )
        conta_receber_obsoleta = ContaReceberOmie.objects.create(
            empresa=self.empresa,
            codigo_lancamento_omie=999002,
            data_previsao=timezone.localdate(),
            data_vencimento=timezone.localdate(),
            valor_documento=100,
            valor_a_receber=100,
            status_titulo="A VENCER",
            ativo_omie=True,
        )
        ContaReceberOmie.objects.filter(pk=conta_receber_obsoleta.pk).update(
            ultima_presenca_omie=timezone.now() - timedelta(days=2)
        )
        sincronizacao = SincronizacaoOmie.objects.create(empresa=self.empresa)

        executar_sincronizacao_omie(sincronizacao.pk)

        sincronizacao.refresh_from_db()
        self.assertEqual(sincronizacao.status, SincronizacaoOmie.Status.CONCLUIDA)
        self.assertEqual(sincronizacao.pagina_atual, 26)
        self.assertEqual(sincronizacao.registros_processados, 26)
        self.assertEqual(CadastroOmie.objects.count(), 2)
        self.assertEqual(
            CadastroOmie.objects.get(codigo_cliente_omie=101).tipo,
            CadastroOmie.Tipo.CLIENTE,
        )
        self.assertEqual(
            CadastroOmie.objects.get(codigo_cliente_omie=202).tipo,
            CadastroOmie.Tipo.FORNECEDOR,
        )
        projeto = ProjetoOmie.objects.get(codigo=303)
        self.assertEqual(projeto.nome, "Projeto 303")
        self.assertEqual(projeto.codigo_integracao, "PROJ-303")
        departamento = DepartamentoOmie.objects.get(codigo="5476993662")
        self.assertEqual(departamento.descricao, "Hinfoluz")
        self.assertEqual(departamento.estrutura, "001.001.001")
        vendedor = VendedorOmie.objects.get(codigo=4290841436)
        self.assertEqual(vendedor.nome, "CRM Omie")
        self.assertEqual(vendedor.codigo_integracao, "CRM Omie")
        self.assertEqual(str(vendedor.comissao), "0.0000")
        self.assertFalse(vendedor.fatura_pedido)
        self.assertFalse(vendedor.visualiza_pedido)
        self.assertFalse(vendedor.inativo)
        self.assertEqual(vendedor.dados_originais["nome"], "CRM Omie")
        produto = ProdutoOmie.objects.get(codigo_produto=3293025013)
        self.assertEqual(produto.codigo, "PRD00041")
        self.assertEqual(produto.descricao, "FILME DE POLIETILENO")
        self.assertEqual(produto.unidade, "KG")
        self.assertEqual(produto.ncm, "3915.90.00")
        self.assertFalse(produto.inativo)
        self.assertEqual(produto.info["dAlt"], "02/07/2021")
        produto_fornecedor = ProdutoFornecedorOmie.objects.get(
            codigo_produto=produto.codigo_produto
        )
        self.assertEqual(produto_fornecedor.produto, produto)
        self.assertEqual(produto_fornecedor.nome_fantasia, "LEVISA")
        self.assertEqual(produto_fornecedor.razao_social, "LEVISA DESCARTAVEIS LTDA - ME")
        self.assertEqual(produto_fornecedor.codigo_fornecedor, 9990499663)
        local_estoque = LocalEstoqueOmie.objects.get(
            codigo_local_estoque=3036783070
        )
        self.assertEqual(local_estoque.codigo, "PADRAO")
        self.assertEqual(local_estoque.descricao, "Local de Estoque Padrao")
        self.assertEqual(local_estoque.tipo, "1")
        self.assertTrue(local_estoque.padrao)
        self.assertFalse(local_estoque.inativo)
        self.assertTrue(local_estoque.disponivel_venda)
        self.assertEqual(local_estoque.data_inclusao.isoformat(), "2024-07-07")
        self.assertEqual(local_estoque.hora_alteracao, "22:54:31")
        posicao = PosicaoEstoqueOmie.objects.get(codigo_produto=3293025013)
        self.assertEqual(posicao.produto, produto)
        self.assertEqual(posicao.local_estoque, local_estoque)
        self.assertEqual(posicao.codigo, "PRD00041")
        self.assertEqual(posicao.codigo_local_estoque, 3036783070)
        self.assertEqual(str(posicao.cmc), "1.2500")
        self.assertEqual(str(posicao.saldo), "8.0000")
        self.assertEqual(str(posicao.fisico), "10.0000")
        self.assertEqual(posicao.dados_originais["nCMC"], 1.25)
        saldo_pendente = SaldoPendenteEstoqueOmie.objects.get(
            codigo_produto=3293025013
        )
        self.assertEqual(saldo_pendente.produto, produto)
        self.assertEqual(saldo_pendente.local_estoque, local_estoque)
        self.assertEqual(saldo_pendente.codigo_local_estoque, 3036783070)
        self.assertEqual(str(saldo_pendente.quantidade_entrada), "9950.0000")
        self.assertEqual(str(saldo_pendente.quantidade_saida), "0.0000")
        self.assertEqual(saldo_pendente.dados_originais["id_prod"], -3293025013)
        movimento_estoque = MovimentoEstoqueOmie.objects.get(
            codigo_movimento=10053281738
        )
        self.assertEqual(movimento_estoque.produto, produto)
        self.assertEqual(movimento_estoque.local_estoque, local_estoque)
        self.assertEqual(movimento_estoque.codigo_origem, "COM")
        self.assertEqual(movimento_estoque.numero_documento, "000002692")
        self.assertEqual(str(movimento_estoque.quantidade_entrada), "10000.0000")
        self.assertEqual(str(movimento_estoque.quantidade_atual), "38480.0000")
        categoria = CategoriaOmie.objects.get(codigo="0.01")
        self.assertEqual(categoria.descricao, "Transferência")
        self.assertEqual(categoria.categoria_superior, "0")
        self.assertTrue(categoria.totalizadora)
        self.assertTrue(categoria.transferencia)
        self.assertTrue(categoria.nao_exibir)
        self.assertFalse(categoria.conta_inativa)
        servico = ServicoOmie.objects.get(codigo_servico=4290828325)
        self.assertEqual(servico.codigo, "SRV00001")
        self.assertEqual(servico.descricao, "SERVICO DE CALIBRACAO")
        self.assertEqual(servico.descricao_completa, "SERVICO DE CALIBRACAO")
        self.assertEqual(servico.categoria_principal, categoria)
        self.assertEqual(servico.codigo_lc116, "14.06")
        self.assertEqual(str(servico.preco_unitario), "150.0000")
        self.assertEqual(str(servico.aliquota_iss), "5.0000")
        self.assertFalse(servico.inativo)
        self.assertEqual(servico.info["dAlt"], "30/09/2025")
        tipo_conta = TipoContaCorrenteOmie.objects.get(codigo="CX")
        self.assertEqual(tipo_conta.descricao, "Caixinha")
        self.assertEqual(tipo_conta.grupo, "CX")
        conta = ContaCorrenteOmie.objects.get(codigo_omie=3036783065)
        self.assertEqual(conta.tipo_conta, tipo_conta)
        self.assertEqual(conta.tipo_codigo, "CX")
        self.assertEqual(conta.descricao, "Caixinha")
        self.assertEqual(str(conta.saldo_inicial), "125.50")
        self.assertEqual(str(conta.valor_limite), "500.00")
        self.assertTrue(conta.nao_resumo)
        self.assertTrue(conta.emite_pix)
        self.assertFalse(conta.inativo)
        self.assertEqual(str(conta.saldo_atual), "9876.54")
        self.assertIsNotNone(conta.saldo_atualizado_em)
        self.assertEqual(conta.dados_originais["extrato"]["nSaldoProvisorio"], 9876.54)
        consultar_extrato_conta_corrente_mock.assert_called_once()
        self.assertEqual(consultar_extrato_conta_corrente_mock.call_args.args[1], conta)
        self.assertEqual(conta.dados_originais["codigo_banco"], "999")
        self.empresa.refresh_from_db()
        self.assertEqual(str(self.empresa.saldo_contas_omie), "219720.53")
        self.assertIsNotNone(self.empresa.saldo_contas_atualizado_em)
        self.assertEqual(
            self.empresa.resumo_financeiro_omie["contaCorrente"]["vTotal"],
            219720.53,
        )
        contrato = ContratoOmie.objects.get(codigo_contrato=4362684823)
        self.assertEqual(contrato.numero_contrato, "2026/00001")
        self.assertEqual(contrato.cliente.codigo_cliente_omie, 101)
        self.assertEqual(contrato.conta_corrente, conta)
        self.assertEqual(contrato.categoria_principal, categoria)
        self.assertEqual(contrato.categoria_reembolso, categoria)
        self.assertEqual(contrato.projeto, projeto)
        self.assertEqual(contrato.vigencia_inicial.isoformat(), "2025-03-05")
        self.assertEqual(contrato.vigencia_final.isoformat(), "2029-05-26")
        self.assertEqual(str(contrato.valor_total_mes), "150.0000")
        self.assertEqual(
            contrato.despesas_reembolsaveis["despesaReembolsavel"][0]["nValorReemb"],
            50,
        )
        item_contrato = ContratoItemOmie.objects.get(codigo_item=4362684824)
        self.assertEqual(item_contrato.contrato, contrato)
        self.assertEqual(item_contrato.servico, servico)
        self.assertEqual(item_contrato.categoria_principal, categoria)
        self.assertEqual(str(item_contrato.quantidade), "1.0000")
        self.assertEqual(str(item_contrato.valor_unitario), "150.0000")
        self.assertEqual(str(item_contrato.valor_total), "150.0000")
        self.assertEqual(str(item_contrato.valor_iss), "7.5000")
        ordem_servico = OrdemServicoOmie.objects.get(codigo_os=4362685093)
        self.assertEqual(ordem_servico.numero_os, "2")
        self.assertEqual(ordem_servico.cliente.codigo_cliente_omie, 101)
        self.assertEqual(ordem_servico.conta_corrente, conta)
        self.assertEqual(ordem_servico.categoria_principal, categoria)
        self.assertEqual(ordem_servico.codigo_vendedor, 4290841436)
        self.assertTrue(ordem_servico.faturada)
        self.assertFalse(ordem_servico.cancelada)
        self.assertEqual(ordem_servico.data_previsao.isoformat(), "2026-05-23")
        self.assertEqual(str(ordem_servico.valor_total), "200.0000")
        self.assertEqual(len(ordem_servico.parcelas), 1)
        item_os = OrdemServicoItemOmie.objects.get(codigo_item=4362684824)
        self.assertEqual(item_os.ordem_servico, ordem_servico)
        self.assertEqual(item_os.servico, servico)
        self.assertEqual(item_os.categoria_principal, categoria)
        self.assertEqual(str(item_os.quantidade), "1.0000")
        self.assertEqual(str(item_os.valor_unitario), "150.0000")
        self.assertEqual(str(item_os.valor_iss), "7.5000")
        self.assertFalse(item_os.reembolso)
        reembolso = OrdemServicoItemOmie.objects.get(codigo_item=4362685095)
        self.assertIsNone(reembolso.servico)
        self.assertTrue(reembolso.reembolso)
        self.assertEqual(str(reembolso.valor_unitario), "50.0000")
        nfse = NfseOmie.objects.get(codigo_nf=4362686000)
        self.assertEqual(nfse.ordem_servico, ordem_servico)
        self.assertEqual(nfse.numero_nfse, "22")
        self.assertEqual(nfse.status_nfse, "F")
        self.assertEqual(nfse.cliente.codigo_cliente_omie, 101)
        self.assertEqual(str(nfse.valor_nfse), "200.0000")
        pedido = PedidoOmie.objects.get(codigo_pedido=3037132866)
        self.assertEqual(pedido.numero_pedido, "1")
        self.assertEqual(pedido.cliente.codigo_cliente_omie, 101)
        self.assertEqual(pedido.conta_corrente, conta)
        self.assertEqual(pedido.categoria_principal, categoria)
        self.assertEqual(pedido.projeto, projeto)
        self.assertTrue(pedido.faturado)
        self.assertFalse(pedido.cancelado)
        self.assertEqual(pedido.data_previsao.isoformat(), "2020-10-14")
        self.assertEqual(str(pedido.valor_total_pedido), "8080.8000")
        item_pedido = PedidoItemOmie.objects.get(codigo_item=3037133403)
        self.assertEqual(item_pedido.pedido, pedido)
        self.assertEqual(item_pedido.produto, produto)
        self.assertEqual(item_pedido.categoria_principal, categoria)
        self.assertEqual(str(item_pedido.quantidade), "3848.0000")
        self.assertEqual(str(item_pedido.valor_unitario), "2.1000")
        self.assertTrue(item_pedido.nao_gerar_financeiro)
        self.assertFalse(item_pedido.nao_movimentar_estoque)
        conta_pagar = ContaPagarOmie.objects.get(
            codigo_lancamento_omie=1344090316
        )
        self.assertEqual(conta_pagar.fornecedor.codigo_cliente_omie, 202)
        self.assertEqual(conta_pagar.conta_corrente, conta)
        self.assertEqual(conta_pagar.categoria_principal, categoria)
        self.assertEqual(conta_pagar.projeto, projeto)
        self.assertEqual(conta_pagar.data_vencimento.isoformat(), "2025-11-04")
        self.assertEqual(str(conta_pagar.valor_documento), "74.89")
        self.assertEqual(str(conta_pagar.valor_a_pagar), "74.89")
        self.assertEqual(conta_pagar.status_titulo, "ATRASADO")
        self.assertTrue(conta_pagar.ativo_omie)
        self.assertIsNotNone(conta_pagar.ultima_presenca_omie)
        self.assertEqual(
            conta_pagar.cnab_integracao_bancaria["codigo_forma_pagamento"],
            "PIX",
        )
        conta_pagar_obsoleta.refresh_from_db()
        self.assertFalse(conta_pagar_obsoleta.ativo_omie)
        movimento = MovimentoFinanceiroOmie.objects.get(
            codigo_titulo=1344090316
        )
        self.assertEqual(movimento.conta_pagar, conta_pagar)
        self.assertEqual(movimento.cliente_fornecedor.codigo_cliente_omie, 202)
        self.assertEqual(movimento.conta_corrente, conta)
        self.assertEqual(movimento.categoria_principal, categoria)
        self.assertEqual(movimento.projeto, projeto)
        self.assertEqual(movimento.grupo, "CONTA_A_PAGAR")
        self.assertEqual(movimento.natureza, "P")
        self.assertEqual(movimento.status, "PAGO")
        self.assertFalse(movimento.liquidado)
        self.assertEqual(str(movimento.valor_titulo), "10000.00")
        self.assertEqual(str(movimento.valor_aberto), "5000.00")
        self.assertEqual(str(movimento.valor_pago), "5000.00")
        titulo_pesquisado = PesqTituloFinanceiroOmie.objects.get(
            codigo_titulo=1344090316
        )
        self.assertEqual(titulo_pesquisado.cliente_fornecedor.codigo_cliente_omie, 202)
        self.assertEqual(titulo_pesquisado.conta_corrente, conta)
        self.assertEqual(titulo_pesquisado.categoria_principal, categoria)
        self.assertEqual(titulo_pesquisado.natureza, "P")
        self.assertEqual(titulo_pesquisado.status, "PAGO")
        self.assertFalse(titulo_pesquisado.liquidado)
        self.assertEqual(titulo_pesquisado.numero_documento_fiscal, "NF500013")
        self.assertEqual(str(titulo_pesquisado.valor_titulo), "10000.00")
        self.assertEqual(str(titulo_pesquisado.valor_aberto), "5000.00")
        self.assertEqual(str(titulo_pesquisado.valor_pago), "5000.00")
        self.assertEqual(titulo_pesquisado.lancamentos[0]["nValLanc"], 5000)
        conta_receber = ContaReceberOmie.objects.get(
            codigo_lancamento_omie=3037854759
        )
        self.assertEqual(conta_receber.cliente.codigo_cliente_omie, 101)
        self.assertEqual(conta_receber.conta_corrente, conta)
        self.assertEqual(conta_receber.categoria_principal, categoria)
        self.assertEqual(conta_receber.projeto, projeto)
        self.assertEqual(
            conta_receber.data_vencimento.isoformat(),
            "2020-10-20",
        )
        self.assertEqual(str(conta_receber.valor_documento), "500.00")
        self.assertEqual(str(conta_receber.valor_a_receber), "500.00")
        self.assertEqual(conta_receber.status_titulo, "CANCELADO")
        self.assertTrue(conta_receber.ativo_omie)
        self.assertIsNotNone(conta_receber.ultima_presenca_omie)
        self.assertEqual(conta_receber.boleto["cGerado"], "N")
        self.assertEqual(conta_receber.codigo_pedido_omie, 3037850626)
        self.assertEqual(conta_receber.tipo_agrupamento, "I")
        conta_receber_obsoleta.refresh_from_db()
        self.assertFalse(conta_receber_obsoleta.ativo_omie)
        lancamento = LancamentoContaCorrenteOmie.objects.get(
            codigo_lancamento_omie=4353703652
        )
        self.assertEqual(lancamento.conta_corrente, conta)
        self.assertEqual(lancamento.categoria_principal, categoria)
        self.assertEqual(lancamento.cliente_fornecedor.codigo_cliente_omie, 101)
        self.assertEqual(lancamento.projeto, projeto)
        self.assertEqual(lancamento.conta_receber, conta_receber)
        self.assertEqual(lancamento.data_lancamento.isoformat(), "2026-04-08")
        self.assertEqual(str(lancamento.valor_lancamento), "2289.50")
        self.assertEqual(lancamento.natureza, "R")
        self.assertEqual(lancamento.origem, "BAXR")
        self.assertEqual(lancamento.departamentos[0]["cCodDep"], "5476993662")
        self.assertEqual(categoria.dados_originais["descricao"], "Transferência")
