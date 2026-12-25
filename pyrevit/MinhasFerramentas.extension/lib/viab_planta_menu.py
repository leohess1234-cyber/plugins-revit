# -*- coding: utf-8 -*-
"""Menu interativo da planta esquemática do pavimento tipo.

À esquerda, as escolhas (apartamentos, elevadores, escada, corredor). À
direita, a planta, que se refaz a cada mudança, e a conferência da norma.
"""
from __future__ import division, print_function

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import System
from System import TimeSpan
from System.Windows import FontWeights, Point, SystemParameters, TextAlignment, Thickness
from System.Windows.Controls import Canvas, TextBlock
from System.Windows.Media import BrushConverter, DoubleCollection, PointCollection
from System.Windows.Shapes import Line, Polygon
from System.Windows.Threading import DispatcherTimer

from pyrevit import forms

import viab_geometria as geo
import viab_norma as norma
import viab_planta as planta
from viab_poligono import centro

CORES_TIPO = ['#FFF6D28B', '#FF9CC7E8', '#FFA9D8B0', '#FFD9B3E6']
CORES_PECA = {
    'escada': '#FFFFFFFF', 'elevador': '#FFEDEDED', 'hall': '#FFFFFFFF', 'shaft': '#FFC9B79C',
    'antecamara': '#FFFFE9E0', 'duto_e': '#FF7FB3FF', 'duto_s': '#FFFF9F7F', 'resgate': '#FF5B9BD5',
}
COR_NUCLEO = '#FF8A8F98'
COR_CORREDOR = '#FFFAFAFA'
TINTA = '#FF24303C'

_LINHA = u"""
      <Grid Margin="0,2,0,2">
        <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/><ColumnDefinition Width="78"/></Grid.ColumnDefinitions>
        <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
          <Border Width="14" Height="14" Background="%(cor)s" BorderBrush="#FF24303C" BorderThickness="0.5" Margin="0,0,7,0"/>
          <TextBlock Text="%(nome)s" VerticalAlignment="Center"/>
        </StackPanel>
        <StackPanel Grid.Column="1" Orientation="Horizontal">
          <Button x:Name="bt_menos%(i)d" Content="&#8722;" Style="{StaticResource passo}"/>
          <TextBlock x:Name="tx_q%(i)d" Text="0" Width="30" TextAlignment="Center" VerticalAlignment="Center" FontWeight="Bold"/>
          <Button x:Name="bt_mais%(i)d" Content="+" Style="{StaticResource passo}"/>
        </StackPanel>
        <StackPanel Grid.Column="2" Orientation="Horizontal" HorizontalAlignment="Right">
          <TextBox x:Name="tb_a%(i)d" Width="46"/><TextBlock Text=" m²" VerticalAlignment="Center"/>
        </StackPanel>
      </Grid>"""

XAML = u"""<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Planta Esquemática: pavimento tipo" Width="1180" Height="800" MinWidth="960" MinHeight="600"
        ShowInTaskbar="False" WindowStartupLocation="CenterScreen" Background="White" FontSize="13">
  <Window.Resources>
    <Style TargetType="TextBox">
      <Setter Property="Height" Value="26"/>
      <Setter Property="VerticalContentAlignment" Value="Center"/>
      <Setter Property="HorizontalContentAlignment" Value="Right"/>
    </Style>
    <Style x:Key="passo" TargetType="Button">
      <Setter Property="Width" Value="26"/>
      <Setter Property="Height" Value="26"/>
      <Setter Property="FontSize" Value="15"/>
    </Style>
    <Style x:Key="titulo" TargetType="TextBlock">
      <Setter Property="FontWeight" Value="Bold"/>
      <Setter Property="Margin" Value="0,14,0,4"/>
    </Style>
    <Style x:Key="nota" TargetType="TextBlock">
      <Setter Property="Foreground" Value="#FF5C6873"/>
      <Setter Property="FontSize" Value="11.5"/>
      <Setter Property="TextWrapping" Value="Wrap"/>
    </Style>
  </Window.Resources>
  <Grid Margin="16,12,16,14">
    <Grid.ColumnDefinitions><ColumnDefinition Width="320"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
    <ScrollViewer VerticalScrollBarVisibility="Auto" Margin="0,0,16,0">
    <StackPanel Margin="0,0,8,0">
      <TextBlock x:Name="tx_predio" Style="{StaticResource nota}"/>
      <TextBlock x:Name="tx_total" FontWeight="Bold" FontSize="15" Margin="0,12,0,4"/>
      %(linhas)s
      <TextBlock x:Name="tx_escala" Style="{StaticResource nota}" Margin="0,4,0,4"/>
      <Button x:Name="bt_sugerir" Content="Sugerir quantidades pra essas áreas" Height="28"/>

      <TextBlock Text="Núcleo" Style="{StaticResource titulo}"/>
      <DockPanel Margin="0,2,0,2">
        <StackPanel DockPanel.Dock="Right" Orientation="Horizontal">
          <Button x:Name="bt_menos_e" Content="&#8722;" Style="{StaticResource passo}"/>
          <TextBlock x:Name="tx_elev" Text="2" Width="30" TextAlignment="Center" VerticalAlignment="Center" FontWeight="Bold"/>
          <Button x:Name="bt_mais_e" Content="+" Style="{StaticResource passo}"/>
        </StackPanel>
        <TextBlock Text="Elevadores" VerticalAlignment="Center"/>
      </DockPanel>
      <TextBlock Text="Tipo de escada" Margin="0,6,0,2"/>
      <ComboBox x:Name="cb_escada" Height="27" VerticalContentAlignment="Center"/>
      <DockPanel Margin="0,6,0,0">
        <TextBox x:Name="tb_escada" Width="64" DockPanel.Dock="Right"/>
        <TextBlock Text="Largura da escada (m)" VerticalAlignment="Center"/>
      </DockPanel>
      <TextBlock x:Name="tx_min_e" Style="{StaticResource nota}"/>

      <TextBlock Text="Incêndio" Style="{StaticResource titulo}"/>
      <CheckBox x:Name="ck_det" Content="Detecção de fumaça no prédio" Margin="0,2,0,2"/>
      <CheckBox x:Name="ck_chuv" Content="Chuveiros automáticos no prédio" Margin="0,2,0,2"/>
      <TextBlock x:Name="tx_dist" Style="{StaticResource nota}"/>

      <TextBlock Text="Corredor" Style="{StaticResource titulo}"/>
      <DockPanel>
        <TextBox x:Name="tb_corr" Width="64" DockPanel.Dock="Right"/>
        <TextBlock Text="Largura (m)" VerticalAlignment="Center"/>
      </DockPanel>
      <TextBlock x:Name="tx_min_c" Style="{StaticResource nota}"/>
      <TextBlock Text="Direção" Margin="0,6,0,2"/>
      <ComboBox x:Name="cb_dir" Height="27" VerticalContentAlignment="Center"/>
    </StackPanel>
    </ScrollViewer>

    <Grid Grid.Column="1">
      <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
      <DockPanel Margin="0,0,0,8">
        <StackPanel Orientation="Horizontal" DockPanel.Dock="Left">
          <Button x:Name="bt_ant" Content="&#9664;" Width="34" Height="28"/>
          <TextBlock x:Name="tx_opcao" Text="" Width="110" TextAlignment="Center" VerticalAlignment="Center" FontWeight="Bold"/>
          <Button x:Name="bt_prox" Content="&#9654;" Width="34" Height="28"/>
        </StackPanel>
        <TextBlock x:Name="tx_resumo" Margin="16,0,0,0" VerticalAlignment="Center" TextWrapping="Wrap"/>
      </DockPanel>
      <Border Grid.Row="1" BorderBrush="#FFD5DAE0" BorderThickness="1" Background="#FFFFFFFF">
        <Canvas x:Name="cv" ClipToBounds="True"/>
      </Border>
      <ScrollViewer Grid.Row="2" MaxHeight="190" VerticalScrollBarVisibility="Auto" Margin="0,8,0,0">
        <StackPanel x:Name="sp_norma"/>
      </ScrollViewer>
      <StackPanel Grid.Row="3" Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,10,0,0">
        <CheckBox x:Name="ck_tres" Content="Desenhar 3 opções de uma vez: esta e as 2 melhores das outras" VerticalAlignment="Center" Margin="0,0,16,0"/>
        <Button x:Name="bt_cancelar" Content="Cancelar" Width="95" Height="30" Margin="0,0,8,0" IsCancel="True"/>
        <Button x:Name="bt_ok" Content="Desenhar no Revit" Width="150" Height="30"/>
      </StackPanel>
    </Grid>
  </Grid>
</Window>"""

_conv = BrushConverter()
_pinceis = {}


def _pincel(cor):
    if cor not in _pinceis:
        b = _conv.ConvertFromString(cor)
        _pinceis[cor] = b
    return _pinceis[cor]


def _n(v, casas=2):
    return ((u"%." + str(casas) + u"f") % float(v)).replace(".", ",")


class MenuPlanta(forms.WPFWindow):
    """predio: P (contorno girado, frente embaixo), altura_saida, h_tipo,
    altura_atico, n_tipos, n_pavs, recuado, lote, frentes, nome."""

    def __init__(self, predio):
        linhas = u"".join(_LINHA % {'i': i, 'nome': t['nome'], 'cor': CORES_TIPO[i]}
                          for i, t in enumerate(planta.TIPOS_PADRAO))
        forms.WPFWindow.__init__(self, XAML.replace(u"%(linhas)s", linhas), literal_string=True)
        self.predio = predio
        self.resposta = None
        self.opcoes, self.atual = [], 0
        self.tipos = [dict(t, qtd=0) for t in planta.TIPOS_PADRAO]
        self.area = geo.area(predio['P'])
        self.pronto = False
        try:
            self.Height = min(self.Height, SystemParameters.WorkArea.Height - 10)
            self.Width = min(self.Width, SystemParameters.WorkArea.Width - 10)
        except Exception:
            pass
        self.tx_predio.Text = u"%s\nPavimento tipo de %s m², %d andares, piso a piso de %s m." % (
            predio.get('nome', u''), _n(self.area), predio['n_tipos'], _n(predio['h_tipo']))

        H, rec = predio['altura_saida'], predio.get('recuado', True)
        self.minimo = norma.tipo_escada_min(H, rec)
        if self.minimo == 'NE':
            self.minimo = 'EP'          # a escada comum não está desenhada nesta versão
        self.cods = [self.minimo] + [c for c in ('EP', 'PF', 'PFP')]
        self.cb_escada.Items.Add(u"Pela norma: %s" % self.minimo)
        for c in ('EP', 'PF', 'PFP'):
            nome = norma.NOMES_ESCADA[c]
            self.cb_escada.Items.Add(nome[0].upper() + nome[1:])
        self.cb_escada.SelectedIndex = 0
        for t in (u"Automática", u"Paralelo à frente", u"Perpendicular à frente"):
            self.cb_dir.Items.Add(t)
        self.cb_dir.SelectedIndex = 0
        self.n_elev = 2
        for i, t in enumerate(self.tipos):
            getattr(self, 'tb_a%d' % i).Text = _n(t['alvo'], 0)
        self.tb_corr.Text = _n(norma.LARGURA_CORREDOR_LONGO)
        self.larg_auto = _n(norma.LARGURA_MIN)   # largura posta pelo menu, não digitada
        self.tb_escada.Text = self.larg_auto
        self.larg_real = 0.0        # largura pedida pelas áreas que saíram na planta
        self._sugerir()

        self.timer = DispatcherTimer()
        self.timer.Interval = TimeSpan.FromMilliseconds(350)
        self.timer.Tick += self._tique
        for i in range(len(self.tipos)):
            getattr(self, 'bt_menos%d' % i).Click += self._passo(i, -1)
            getattr(self, 'bt_mais%d' % i).Click += self._passo(i, 1)
            getattr(self, 'tb_a%d' % i).TextChanged += self.mudou
        self.bt_menos_e.Click += self._passo_elev(-1)
        self.bt_mais_e.Click += self._passo_elev(1)
        self.bt_sugerir.Click += self.sugerir
        self.tb_corr.TextChanged += self.mudou
        self.tb_escada.TextChanged += self.mudou
        self.cb_escada.SelectionChanged += self.mudou
        self.cb_dir.SelectionChanged += self.mudou
        self.ck_det.Click += self.mudou
        self.ck_chuv.Click += self.mudou
        self.bt_ant.Click += self._andar(-1)
        self.bt_prox.Click += self._andar(1)
        self.cv.SizeChanged += self.redesenhar
        self.bt_ok.Click += self.desenhar_no_revit
        self.pronto = True
        self.recalcular()

    # --- entradas ---------------------------------------------------

    def _passo(self, i, d):
        def f(sender, args):
            self.tipos[i]['qtd'] = max(0, min(40, self.tipos[i]['qtd'] + d))
            self.mudou(None, None)
        return f

    def _passo_elev(self, d):
        def f(sender, args):
            self.n_elev = max(1, min(4, self.n_elev + d))
            self.mudou(None, None)
        return f

    def _andar(self, d):
        def f(sender, args):
            if self.opcoes:
                self.atual = (self.atual + d) % len(self.opcoes)
                self.mostrar()
        return f

    def _ler_areas(self):
        ok = True
        for i, t in enumerate(self.tipos):
            v = geo.ler_numero(getattr(self, 'tb_a%d' % i).Text)
            if v is None or not 12.0 <= v <= 400.0:
                ok = False
            else:
                t['alvo'] = v
        return ok

    def _privativa(self):
        """Área pra apartamentos, pela planta atual ou por estimativa."""
        if self.opcoes:
            return self.opcoes[self.atual]['area_apt']
        return self.area * 0.85

    def _sugerir(self):
        tem = [t['qtd'] for t in self.tipos]
        pr = tem if sum(tem) else planta.PROPORCAO_PADRAO
        q = planta.sugerir_quantidades(self._privativa(), self.tipos, pr)
        for t, v in zip(self.tipos, q):
            t['qtd'] = v

    def sugerir(self, sender, args):
        if self._ler_areas():
            self._sugerir()
            self.mudou(None, None)

    def mudou(self, sender, args):
        if not self.pronto:
            return
        self.larg_real = 0.0
        self._mostrar_quantidades()
        self.bt_ok.IsEnabled = False
        self.tx_opcao.Text = u"calculando..."
        self.timer.Stop()
        self.timer.Start()

    def _tique(self, sender, args):
        self.timer.Stop()
        self.recalcular()

    def _mostrar_quantidades(self):
        for i, t in enumerate(self.tipos):
            getattr(self, 'tx_q%d' % i).Text = u"%d" % t['qtd']
        n = sum(t['qtd'] for t in self.tipos)
        self.tx_total.Text = u"%d apartamento%s por andar" % (n, u"" if n == 1 else u"s")
        self.tx_elev.Text = u"%d" % self.n_elev

    # --- conta ------------------------------------------------------

    def ler(self):
        """Devolve (cfg, erros)."""
        erros = []
        if not self._ler_areas():
            erros.append(u"Área dos apartamentos: usa valores entre 12 e 400 m².")
        if sum(t['qtd'] for t in self.tipos) < 1:
            erros.append(u"Coloca pelo menos um apartamento.")
        pop = planta.populacao_prevista(self.tipos)
        cmin = norma.largura_corredor_min(pop, 0.0)
        emin = norma.largura_escada_min(pop)
        # enquanto a pessoa não digitar outra largura, a escada acompanha o mínimo
        auto = _n(max(emin, self.larg_real))
        if self.tb_escada.Text == self.larg_auto and auto != self.larg_auto:
            self.pronto = False
            self.tb_escada.Text = auto
            self.pronto = True
            self.larg_auto = auto
        c, e = geo.ler_numero(self.tb_corr.Text), geo.ler_numero(self.tb_escada.Text)
        self.tx_min_e.Text = u"Mínimo %s m pra %d pessoas por andar (NPT 011)" % (_n(emin), pop)
        self.tx_min_c.Text = u"Mínimo %s m, ou %s m se passar de 10 m de extensão (NPT 011 e NBR 9050)" % (
            _n(cmin), _n(max(cmin, norma.LARGURA_CORREDOR_LONGO)))
        if e is None or e < emin - 1e-6 or e > 3.0:
            erros.append(u"Largura da escada: usa de %s a 3,00 m." % _n(emin))
        if c is None or c < cmin - 1e-6 or c > 4.0:
            erros.append(u"Largura do corredor: usa de %s a 4,00 m." % _n(cmin))
        det, chuv = bool(self.ck_det.IsChecked), bool(self.ck_chuv.IsChecked)
        dist = norma.dist_max(1, chuv, det)
        self.tx_dist.Text = u"Caminho até a escada: até %s m (NPT 011, Tabela 2)" % _n(dist, 0)
        cfg = {'larg_corredor': c, 'larg_escada': e, 'n_elev': self.n_elev,
               'tipo_escada': self.cods[self.cb_escada.SelectedIndex], 'h_tipo': self.predio['h_tipo'],
               'n_antecamaras': max(1, self.predio['n_pavs'] - 1), 'dist_max': dist,
               'deteccao': det, 'chuveiros': chuv}
        return cfg, erros

    def recalcular(self):
        self._mostrar_quantidades()
        cfg, erros = self.ler()
        antes = self.opcoes[self.atual] if self.opcoes else None
        self.opcoes, self.atual = [], 0
        self.cfg = cfg
        if not erros:
            try:
                self.opcoes = self._procurar(cfg)
                pede = norma.largura_escada_min(self.opcoes[0]['populacao']) if self.opcoes else 0.0
                if pede > cfg['larg_escada'] + 1e-6 and self.tb_escada.Text == self.larg_auto:
                    # as áreas saíram maiores que as desejadas e pedem escada mais larga
                    self.larg_real = pede
                    cfg, erros = self.ler()
                    self.cfg = cfg
                    self.opcoes = self._procurar(cfg)
            except ValueError as ex:
                erros = [str(ex)]
            if not self.opcoes and not erros:
                erros = [u"Não achei uma planta com essas medidas. Tenta mudar a quantidade de "
                         u"apartamentos, o tipo de escada ou a direção do corredor."]
        if antes is not None and self.opcoes:
            # fica na opção mais parecida com a que estava na tela
            d = [abs(o['_c'][0] - antes['_c'][0]) + abs(o['_c'][1] - antes['_c'][1]) +
                 abs(o['_k'][0] - antes['_k'][0]) + abs(o['_k'][1] - antes['_k'][1]) for o in self.opcoes]
            i = d.index(min(d))
            if min(d) < 6.0 and self.opcoes[i]['nota'] > self.opcoes[0]['nota'] - 0.06:
                self.atual = i
        self.erros = erros
        self.mostrar()

    def _procurar(self, cfg):
        return planta.procurar(self.predio['P'], cfg, self.tipos,
                               ('auto', 'paralelo', 'perpendicular')[self.cb_dir.SelectedIndex])

    # --- saída ------------------------------------------------------

    def mostrar(self):
        self.sp_norma.Children.Clear()
        tem = bool(self.opcoes)
        self.bt_ant.IsEnabled = self.bt_prox.IsEnabled = len(self.opcoes) > 1
        if not tem:
            self.tx_opcao.Text = u"sem planta"
            self.tx_resumo.Text = u""
            self.tx_escala.Text = u""
            for e in self.erros:
                self._linha_norma('erro', e)
            self.bt_ok.IsEnabled = False
            self.redesenhar(None, None)
            return
        o = self.opcoes[self.atual]
        self.tx_opcao.Text = u"Opção %d de %d" % (self.atual + 1, len(self.opcoes))
        self.tx_resumo.Text = u"%s%% de área privativa. Núcleo %s m², corredor %s m²." % (
            _n(100.0 * o['area_apt'] / o['area_total'], 1), _n(o['area_nucleo'], 1), _n(o['area_corredor'], 1))
        k = (o['escala'] - 1.0) * 100.0
        if abs(k) < 2.0:
            self.tx_escala.Text = u"As áreas saem perto das desejadas."
        elif k > 0:
            self.tx_escala.Text = u"Sobra espaço: em média, %s%% maiores que as áreas desejadas." % _n(k, 0)
        else:
            self.tx_escala.Text = u"Apertado: em média, %s%% menores que as áreas desejadas." % _n(-k, 0)
        self.conferencia = planta.conferir(o, self.cfg, self.predio)
        for sit, txt in sorted(self.conferencia, key=lambda c: {'erro': 0, 'atencao': 1, 'ok': 2}[c[0]]):
            self._linha_norma(sit, txt)
        self.bt_ok.IsEnabled = not [1 for s, _ in self.conferencia if s == 'erro']
        self.redesenhar(None, None)

    def _linha_norma(self, sit, txt):
        t = TextBlock()
        t.Text = {'ok': u"\u2713  ", 'atencao': u"!  ", 'erro': u"\u2717  "}[sit] + txt
        t.Foreground = _pincel({'ok': '#FF2E6B3E', 'atencao': '#FF8A5A00', 'erro': '#FFB3261E'}[sit])
        t.TextWrapping = System.Windows.TextWrapping.Wrap
        t.FontSize = 12
        t.Margin = Thickness(0, 1, 0, 1)
        self.sp_norma.Children.Add(t)

    def redesenhar(self, sender, args):
        cv = self.cv
        cv.Children.Clear()
        W, H = cv.ActualWidth, cv.ActualHeight
        if W < 50 or H < 50:
            return
        P = self.predio['P']
        o = self.opcoes[self.atual] if self.opcoes else None
        xs, ys = [p[0] for p in P], [p[1] for p in P]
        rodape = 24.0
        esc = min((W - 30) / (max(xs) - min(xs)), (H - 30 - rodape) / (max(ys) - min(ys)))
        ox = (W - esc * (max(xs) - min(xs))) / 2.0 - esc * min(xs)
        oy = (H - rodape + esc * (max(ys) - min(ys))) / 2.0 + esc * min(ys)

        def f(p):
            return Point(ox + esc * p[0], oy - esc * p[1])

        def pol(pts, cor, traco, esp):
            g = Polygon()
            c = PointCollection()
            for p in pts:
                c.Add(f(p))
            g.Points = c
            if cor:
                g.Fill = _pincel(cor)
            g.Stroke = _pincel(traco)
            g.StrokeThickness = esp
            cv.Children.Add(g)

        def lin(p, q, cor, esp):
            l = Line()
            a, b = f(p), f(q)
            l.X1, l.Y1, l.X2, l.Y2 = a.X, a.Y, b.X, b.Y
            l.Stroke = _pincel(cor)
            l.StrokeThickness = esp
            cv.Children.Add(l)

        def texto(p, s, tam, negrito=False, cor=TINTA):
            t = TextBlock()
            t.Text = s
            t.FontSize = tam
            t.Foreground = _pincel(cor)
            t.TextAlignment = TextAlignment.Center
            if negrito:
                t.FontWeight = FontWeights.Bold
            t.Measure(System.Windows.Size(1000.0, 1000.0))
            a = f(p)
            Canvas.SetLeft(t, a.X - t.DesiredSize.Width / 2.0)
            Canvas.SetTop(t, a.Y - t.DesiredSize.Height / 2.0)
            cv.Children.Add(t)

        if o is None:
            pol(P, '#FFF1F4F7', TINTA, 2)
        else:
            for a in o['aptos']:
                pol(a['pol'], CORES_TIPO[a['tipo']], TINTA, 1.6)
            for s in o['sobras']:
                pol(s, '#FFDDDDDD', TINTA, 1)
            pol(o['corredor'], COR_CORREDOR, TINTA, 1)
            n = o['nucleo']
            pol(n['pol'], COR_NUCLEO, TINTA, 1.6)
            for k, q in n['pecas']:
                pol(q, CORES_PECA[k], TINTA, 0.6)
            for p, q in n['linhas']:
                lin(p, q, '#FF5C6873', 0.6)
            for k, p, q, c in n['portas']:
                lin(p, q, '#FFFFFFFF', 3)
                if k == 'elevador':
                    lin(p, q, '#FF2E6B3E', 2)
                else:
                    lin(p, c, '#FFB3261E', 1.4)
            if n.get('janela'):
                lin(n['janela'][0], n['janela'][1], '#FF1B9BD1', 5)
            for a in o['aptos']:
                p, q, c = a['porta']
                lin(p, q, '#FFFFFFFF', 3)
                lin(p, c, TINTA, 1.2)
            pol(P, None, TINTA, 2.4)
            tam = max(8.0, min(12.0, esc * 0.62))
            for a in o['aptos']:
                texto(centro(a['pol']), u"%s\n%s m²" % (a['nome_tipo'], _n(a['area'], 1)), tam)
        baixo = ((min(xs) + max(xs)) / 2.0, min(ys) - 14.0 / esc)
        texto(baixo, u"FRENTE DO LOTE", 11, True, '#FF5C6873')

    def desenhar_no_revit(self, sender, args):
        if not self.opcoes:
            return
        ordem = [self.atual]
        if self.ck_tres.IsChecked:
            # as opções já vêm da melhor pra pior; pula as que não atendem a norma
            for i, o in enumerate(self.opcoes):
                if i != self.atual and len(ordem) < 3 and \
                        not [1 for s, _ in planta.conferir(o, self.cfg, self.predio) if s == 'erro']:
                    ordem.append(i)
        self.resposta = [(self.opcoes[i], self.cfg, [dict(t) for t in self.tipos],
                          planta.conferir(self.opcoes[i], self.cfg, self.predio), i + 1) for i in ordem]
        self.Close()


def pedir_planta(predio):
    """Abre o menu. Devolve [(planta, cfg, tipos, conferência, nº da opção)] ou None.

    A primeira é a que estava na tela; com a caixinha marcada vêm até 3."""
    w = MenuPlanta(predio)
    w.show_dialog()
    return w.resposta
