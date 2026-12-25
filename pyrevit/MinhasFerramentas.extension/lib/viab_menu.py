# -*- coding: utf-8 -*-
"""Menu do estudo de massa: frente do lote, coeficiente, alturas e coroamento.

Abre com os valores do arquivo do lote (.json) já preenchidos. O que for
mudado aqui vale só pra essa rodada: o arquivo do lote não é alterado.
"""
from __future__ import division, print_function

import copy

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import System
from System.Windows import FontWeights, Point
from System.Windows.Controls import Canvas, TextBlock
from System.Windows.Media import BrushConverter, PointCollection
from System.Windows.Shapes import Line, Polygon

from pyrevit import forms

import viab_geometria as geo

XAML = u"""<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Massa de Estudo" Width="860" SizeToContent="Height"
        ResizeMode="NoResize" ShowInTaskbar="False" WindowStartupLocation="CenterScreen"
        Background="White" FontSize="13">
  <Window.Resources>
    <Style TargetType="TextBox">
      <Setter Property="Width" Value="80"/>
      <Setter Property="Height" Value="26"/>
      <Setter Property="Margin" Value="0,3,0,3"/>
      <Setter Property="VerticalContentAlignment" Value="Center"/>
      <Setter Property="HorizontalContentAlignment" Value="Right"/>
    </Style>
    <Style TargetType="ComboBox">
      <Setter Property="Width" Value="190"/>
      <Setter Property="Height" Value="27"/>
      <Setter Property="Margin" Value="0,3,0,3"/>
      <Setter Property="VerticalContentAlignment" Value="Center"/>
    </Style>
  </Window.Resources>
  <StackPanel Margin="20,14,20,18">
    <Grid>
      <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="28"/><ColumnDefinition Width="370"/></Grid.ColumnDefinitions>
      <StackPanel>
        <TextBlock Text="Lote" FontWeight="Bold" Margin="0,0,0,4"/>
        <Border BorderBrush="#FFD5DAE0" BorderThickness="1" Background="White">
          <Canvas x:Name="cv" Height="250" ClipToBounds="True" Background="White" Cursor="Hand"/>
        </Border>
        <TextBlock Text="A frente está em vermelho. Clica em outro lado pra trocar." Foreground="#FF5C6873" FontSize="11.5" Margin="0,3,0,3"/>
        <DockPanel><ComboBox x:Name="cb_frente" DockPanel.Dock="Right"/><TextBlock Text="Frente do lote" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><ComboBox x:Name="cb_esquina" DockPanel.Dock="Right"/><TextBlock Text="Outra rua (lote de esquina)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><ComboBox x:Name="cb_ca" DockPanel.Dock="Right"/><TextBlock Text="Coeficiente" VerticalAlignment="Center"/></DockPanel>
      </StackPanel>
      <StackPanel Grid.Column="2">
        <TextBlock Text="Altura dos pavimentos, piso a piso (m)" FontWeight="Bold" Margin="0,0,0,4"/>
        <DockPanel x:Name="linha_terreo"><TextBox x:Name="tb_terreo" DockPanel.Dock="Right"/><TextBlock Text="Térreo" VerticalAlignment="Center"/></DockPanel>
        <DockPanel x:Name="linha_emb"><TextBox x:Name="tb_emb" DockPanel.Dock="Right"/><TextBlock x:Name="lb_emb" Text="2º pavimento" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_tipo" DockPanel.Dock="Right"/><TextBlock Text="Pavimento tipo" VerticalAlignment="Center"/></DockPanel>

        <TextBlock Text="Coroamento" FontWeight="Bold" Margin="0,14,0,4"/>
        <CheckBox x:Name="ck_atico" Content="Ático" Margin="0,2,0,2"/>
        <StackPanel x:Name="gr_atico" Margin="22,0,0,4">
          <DockPanel><TextBox x:Name="tb_atico_pct" DockPanel.Dock="Right"/><TextBlock Text="Área (% do pavimento tipo, até 33,33)" VerticalAlignment="Center"/></DockPanel>
          <DockPanel><TextBox x:Name="tb_atico_h" DockPanel.Dock="Right"/><TextBlock Text="Altura (m)" VerticalAlignment="Center"/></DockPanel>
        </StackPanel>
        <CheckBox x:Name="ck_tec" Content="Caixa d'água e casa de máquinas" Margin="0,2,0,2"/>
        <StackPanel x:Name="gr_tec" Margin="22,0,0,4">
          <DockPanel><TextBox x:Name="tb_tec_area" DockPanel.Dock="Right"/><TextBlock Text="Área (m²)" VerticalAlignment="Center"/></DockPanel>
          <DockPanel><TextBox x:Name="tb_tec_h" DockPanel.Dock="Right"/><TextBlock Text="Altura (m)" VerticalAlignment="Center"/></DockPanel>
        </StackPanel>
      </StackPanel>
    </Grid>

    <Border Background="#FFF1F4F7" Padding="10,8,10,8" Margin="0,12,0,0">
      <TextBlock x:Name="tx_resumo" TextWrapping="Wrap" Foreground="#FF24303C"/>
    </Border>
    <TextBlock x:Name="tx_aviso" TextWrapping="Wrap" Foreground="#FFB3261E" Margin="0,8,0,0"/>
    <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,12,0,0">
      <Button x:Name="bt_cancelar" Content="Cancelar" Width="95" Height="30" Margin="0,0,8,0" IsCancel="True"/>
      <Button x:Name="bt_ok" Content="Gerar massa" Width="120" Height="30" IsDefault="True"/>
    </StackPanel>
  </StackPanel>
</Window>"""

_conv = BrushConverter()


def _txt(v):
    return ("%.2f" % float(v)).replace(".", ",")


class MenuAlturas(forms.WPFWindow):
    def __init__(self, params, lote_m):
        forms.WPFWindow.__init__(self, XAML, literal_string=True)
        self.params = params
        self.lote_m = lote_m
        self.lote = geo.lote_limpo(lote_m)
        self.lados = geo.lados(self.lote)
        self.n_emb = int(params.get("pav_embasamento", 2))
        self.resposta = None
        self._cheio = {}
        alt = params["altura_pavimento_m"]
        cor = geo.ler_coroamento(params)

        # frente: sugere o lado com a medida da testada, mas quem decide é a pessoa
        self.sugeridos = geo.lados_da_testada(self.lote, float(params["testada_m"]))
        self.cb_esquina.Items.Add(u"Não tem")
        for i, l in enumerate(self.lados):
            nome = u"Lado %d: %s m" % (i + 1, _txt(geo.comprimento(l)))
            self.cb_frente.Items.Add(nome)
            self.cb_esquina.Items.Add(nome)
        self.cb_frente.SelectedIndex = self.sugeridos[0] if self.sugeridos else -1
        self.cb_esquina.SelectedIndex = 0
        ca = params["coef_aproveitamento"]
        self.cas = [float(ca["basico"])]
        self.cb_ca.Items.Add(u"Básico (%s)" % _txt(ca["basico"]))
        if ca.get("maximo"):
            self.cas.append(float(ca["maximo"]))
            self.cb_ca.Items.Add(u"Máximo, com compra (%s)" % _txt(ca["maximo"]))
        self.cb_ca.SelectedIndex = 0

        self.tb_terreo.Text = _txt(alt["terreo"])
        self.tb_emb.Text = _txt(alt["embasamento"])
        self.tb_tipo.Text = _txt(alt["tipo"])
        if self.n_emb < 1:
            self.linha_terreo.IsEnabled = False
        if self.n_emb < 2:
            self.linha_emb.IsEnabled = False
        elif self.n_emb > 2:
            self.lb_emb.Text = u"2º ao %dº pavimento (cada)" % self.n_emb
        self.ck_atico.IsChecked = bool(cor["atico"])
        self.tb_atico_pct.Text = _txt(cor["atico_fracao"] * 100.0)
        self.tb_atico_h.Text = _txt(cor["atico_altura_m"])
        self.ck_tec.IsChecked = bool(cor["tecnico"])
        self.tb_tec_area.Text = _txt(cor["tecnico_area_m2"])
        self.tb_tec_h.Text = _txt(cor["tecnico_altura_m"])
        for tb in (self.tb_terreo, self.tb_emb, self.tb_tipo, self.tb_atico_pct,
                   self.tb_atico_h, self.tb_tec_area, self.tb_tec_h):
            tb.TextChanged += self.atualizar
        for ck in (self.ck_atico, self.ck_tec):
            ck.Click += self.atualizar
        for cb in (self.cb_frente, self.cb_esquina, self.cb_ca):
            cb.SelectionChanged += self.atualizar
        self.cv.SizeChanged += self.redesenhar
        self.cv.MouseLeftButtonDown += self.clicar_lado
        self.bt_ok.Click += self.gerar
        self.atualizar(None, None)

    # --- entradas ---------------------------------------------------

    def frentes(self):
        """Lados da rua, o principal primeiro. Lista vazia se falta escolher."""
        i, j = self.cb_frente.SelectedIndex, self.cb_esquina.SelectedIndex - 1
        if i < 0:
            return []
        return [i, j] if j >= 0 and j != i else [i]

    def ca(self):
        return self.cas[max(0, self.cb_ca.SelectedIndex)]

    def ler(self):
        n = geo.ler_numero
        alt = dict(self.params["altura_pavimento_m"])
        if self.n_emb > 0:
            alt["terreo"] = n(self.tb_terreo.Text)
        alt["tipo"] = n(self.tb_tipo.Text)
        if self.n_emb > 1:
            alt["embasamento"] = n(self.tb_emb.Text)
        cor = geo.ler_coroamento(self.params)
        cor["atico"] = bool(self.ck_atico.IsChecked)
        cor["tecnico"] = bool(self.ck_tec.IsChecked)
        # campo de item desmarcado não conta
        if cor["atico"]:
            pct = n(self.tb_atico_pct.Text)
            cor["atico_fracao"] = None if pct is None else pct / 100.0
            cor["atico_altura_m"] = n(self.tb_atico_h.Text)
        if cor["tecnico"]:
            cor["tecnico_area_m2"] = n(self.tb_tec_area.Text)
            cor["tecnico_altura_m"] = n(self.tb_tec_h.Text)
        return alt, cor

    # --- conta ------------------------------------------------------

    def _tipos_cheios(self):
        """Pavimentos tipo que o coeficiente deixa, sem contar o limite de altura."""
        chave = (self.ca(), tuple(self.frentes()))
        if chave not in self._cheio:
            p0 = copy.deepcopy(self.params)
            p0["coroamento"] = {"atico": False, "tecnico": False}
            p0["altura_maxima_m"] = None
            r0 = geo.calcular_estudo(p0, self.lote_m, chave[0], list(chave[1]))
            self._cheio[chave] = len([p for p in r0["pavimentos"] if p["tipo"] == "torre"])
        return self._cheio[chave]

    def _conta(self):
        """Devolve (erros, avisos, texto do resumo)."""
        alt, cor = self.ler()
        if not self.frentes():
            return [u"Escolhe a frente do lote: nenhum lado tem os %s m da testada." % _txt(self.params["testada_m"])], [], u""
        erros, avisos = geo.conferir_alturas(alt, cor, self.n_emb)
        if erros:
            return erros, [], u""
        try:
            tipos = self._tipos_cheios()
        except ValueError as e:
            return [str(e)], [], u""
        base = sum(geo.alturas_dos_pavimentos(alt, self.n_emb, 0))
        alt_max = self.params.get("altura_maxima_m")
        if alt_max:
            livre = float(alt_max) - base - geo.altura_coroamento(cor)
            tipos = max(0, min(tipos, int((livre + 1e-6) // alt["tipo"])))
        if len(self.sugeridos) > 1 and self.cb_frente.SelectedIndex in self.sugeridos:
            avisos = avisos + [u"Mais de um lado tem a medida da testada. Confere no desenho se a frente é a certa."]
        laje = base + tipos * alt["tipo"]
        return [], avisos, (u"%d pavimentos tipo. Altura até a última laje: %s m. Até o topo, com o coroamento: %s m."
                            % (tipos, _txt(laje), _txt(laje + geo.altura_coroamento(cor))))

    def atualizar(self, sender, args):
        self.gr_atico.IsEnabled = bool(self.ck_atico.IsChecked)
        self.gr_tec.IsEnabled = bool(self.ck_tec.IsChecked)
        erros, avisos, texto = self._conta()
        self.bt_ok.IsEnabled = not erros
        self.tx_aviso.Text = u"\n".join(erros or avisos)
        self.tx_resumo.Text = texto or u"Corrige os valores pra ver as alturas."
        self.redesenhar(None, None)

    # --- desenho do lote --------------------------------------------

    def _escala(self):
        W, H = self.cv.ActualWidth, self.cv.ActualHeight
        if W < 50 or H < 50:
            return None
        xs, ys = [p[0] for p in self.lote], [p[1] for p in self.lote]
        k = min((W - 70.0) / (max(xs) - min(xs)), (H - 50.0) / (max(ys) - min(ys)))
        mx, my = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        return lambda p: Point(W / 2.0 + k * (p[0] - mx), H / 2.0 - k * (p[1] - my))

    def redesenhar(self, sender, args):
        self.cv.Children.Clear()
        f = self._escala()
        if f is None:
            return
        g, c = Polygon(), PointCollection()
        for p in self.lote:
            c.Add(f(p))
        g.Points = c
        g.Fill = _conv.ConvertFromString("#FFF1F4F7")
        g.Stroke = _conv.ConvertFromString("#FF24303C")
        g.StrokeThickness = 1.5
        self.cv.Children.Add(g)
        fr = self.frentes()
        for i, (a, b) in enumerate(self.lados):
            p, q = f(a), f(b)
            d = max(1e-6, ((q.X - p.X) ** 2 + (q.Y - p.Y) ** 2) ** 0.5)
            if i in fr:
                l = Line()
                l.X1, l.Y1, l.X2, l.Y2 = p.X, p.Y, q.X, q.Y
                l.Stroke = _conv.ConvertFromString("#FFB3261E")
                l.StrokeThickness = 5
                self.cv.Children.Add(l)
            elif d < 14:                            # lado pequeno demais pra caber o número
                continue
            t = TextBlock()
            t.Text = u"%d" % (i + 1)
            t.FontSize = 11
            t.Foreground = _conv.ConvertFromString("#FFB3261E" if i in fr else "#FF5C6873")
            if i in fr:
                t.FontWeight = FontWeights.Bold
            t.Measure(System.Windows.Size(1000.0, 1000.0))
            # número do lado de fora do lote
            Canvas.SetLeft(t, (p.X + q.X) / 2.0 - (q.Y - p.Y) / d * 12.0 - t.DesiredSize.Width / 2.0)
            Canvas.SetTop(t, (p.Y + q.Y) / 2.0 + (q.X - p.X) / d * 12.0 - t.DesiredSize.Height / 2.0)
            self.cv.Children.Add(t)

    def clicar_lado(self, sender, args):
        f = self._escala()
        if f is None:
            return
        m = args.GetPosition(self.cv)
        dist = []
        for i, (a, b) in enumerate(self.lados):
            p, q = f(a), f(b)
            dist.append((geo.dist_ponto_lado((m.X, m.Y), ((p.X, p.Y), (q.X, q.Y))), i))
        d, i = min(dist)
        if d < 40.0:
            self.cb_frente.SelectedIndex = i

    def gerar(self, sender, args):
        erros, avisos, _ = self._conta()
        if erros:
            return
        alt, cor = self.ler()
        self.resposta = (alt, cor, self.ca(), self.frentes(), geo.conferir_alturas(alt, cor, self.n_emb)[1])
        self.Close()


def pedir_alturas(params, lote_m):
    """Mostra o menu. Devolve (params com as escolhas, coeficiente, lados da rua, avisos),
    ou None se cancelar."""
    w = MenuAlturas(params, lote_m)
    w.show_dialog()
    if w.resposta is None:
        return None
    alt, cor, ca, frentes, avisos = w.resposta
    novo = copy.deepcopy(params)
    novo["altura_pavimento_m"] = alt
    novo["coroamento"] = cor
    return novo, ca, frentes, avisos
