"""python tools/testes/test_fluxo.py — leitura do histórico, com cards fictícios."""
import os, sys, unittest
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from fluxo import CAB, analisar, candidato, coletar, ler_comentario

H = "Microsoft.VSTS.Scheduling."
MENCAO = '<a href="#" data-vss-mention="version:2.0,abc">@Pessoa</a> '


def rev(dia, estado="Em Andamento", **k):
    f = {"System.ChangedDate": f"2026-12-{dia}T15:00:00Z", "System.State": estado, "System.WorkItemType": "Task"}
    f.update({{"feito": H + "CompletedWork", "resta": H + "RemainingWork", "imp": "Custom.Impedimento", "tags": "System.Tags",
               "hist": "System.History", "sprint": "System.IterationPath"}[c]: v for c, v in k.items()})
    return f


def ver(*r):
    return dict(zip(CAB, analisar(1, list(r), lambda t: t.replace("ACME", "[cliente]"))))


class Fluxo(unittest.TestCase):
    def test_sprint_e_comentario_nao_sao_avanco(self):
        x = ver(rev("01", "To do"), rev("07"), rev("20", sprint="nova"), rev("21", hist="oi"))
        self.assertEqual((x["Última Movimentação"], x["Tipo da Movimentação"]), ("2026-12-07 12:00", "Mudança de estado"))

    def test_horas_sao_avanco_mas_vazio_para_zero_nao(self):
        self.assertEqual(ver(rev("07"), rev("08", feito=2))["Última Movimentação"][:10], "2026-12-08")
        self.assertEqual(ver(rev("07"), rev("08", feito=0, resta=0))["Tipo da Movimentação"], "Criação")

    def test_impedimento_remarcado_conta_da_ultima_marcacao(self):
        x = ver(rev("07", imp=True), rev("08", imp=False), rev("10", imp=True))
        self.assertEqual((x["Impedido Desde"][:10], x["Impedimento Retirado Em"]), ("2026-12-10", ""))
        self.assertEqual(ver(rev("07", imp=True), rev("08", imp=False))["Impedimento Retirado Em"][:10], "2026-12-08")

    def test_tag_recolocada_tem_data_nova(self):
        x = ver(rev("07", tags="Triagem LT"), rev("08"), rev("09", tags="Deploy; triagem lt"), rev("10", tags="triagem lt; x"))
        self.assertEqual((x["Triagem LT Em"][:10], x["Escalado Head Em"]), ("2026-12-09", ""))
        self.assertEqual(ver(rev("07", tags="Triagem LT"), rev("08"))["Triagem LT Em"], "")

    def test_motivo_ignora_outras_tags_e_esconde_cliente(self):
        self.assertEqual(ver(rev("07", tags="Deploy; Aguardando ACME"))["Motivo"], "Aguardando [cliente]")
        com_campo = dict(rev("07", tags="Deploy"), **{"Custom.MotivodoImpediento": "Técnico"})
        self.assertEqual(ver(com_campo)["Motivo"], "Técnico")

    def test_comentario_antigo_nao_vale_para_o_impedimento(self):
        c = MENCAO + "volta em 30/12"
        self.assertEqual(ver(rev("06", hist=c), rev("07", imp=True))["Comentário no Impedimento"], "Não")
        x = ver(rev("07", imp=True), rev("08", imp=True, hist=c))
        self.assertEqual((x["Cita Pessoa"], x["Cita Data"]), ("Sim", "Sim"))

    def test_data_em_link_e_card_citado_nao_contam(self):
        self.assertEqual(ler_comentario('veja https://x.com/12/11/a <a data-vss-mention="version:1.0">#10</a>'), (False, False))
        self.assertEqual(ler_comentario("fica para 05/01"), (False, True))

    def test_candidatos(self):
        self.assertFalse(candidato("Task", "To do"))
        self.assertFalse(candidato("Task", "Concluído"))
        self.assertTrue(candidato("Task", "Revisão Técnica"))
        self.assertTrue(candidato("Bug", "Em Andamento"))
        self.assertFalse(candidato("User Story", "Em Andamento"))

    def test_falha_em_um_card_nao_derruba_os_outros(self):
        class Az:
            ruins = {2}

            def pedir(self, caminho, **k):
                if int(caminho.split("/")[-2]) in self.ruins:
                    raise OSError("sem rede")
                return {"value": [{"fields": rev("07")}]}
        az, avisos, itens = Az(), [], [[1, "a", "Task", "Em Andamento"], [2, "b", "Task", "Em Andamento"]]
        linhas = coletar(az, itens, set(), [], avisos)
        self.assertEqual([l[-1] for l in linhas[1:]], ["OK", "Falha ao ler o histórico"])
        self.assertEqual(len(avisos), 1)
        az.ruins = {1, 2}
        self.assertRaises(RuntimeError, coletar, az, itens, set(), [], [])


unittest.main()
