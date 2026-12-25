# -*- coding: utf-8 -*-
"""Menu do pavimento tipo: prévia do layout de cada apartamento.

A planta aparece na hora e os apartamentos vão sendo resolvidos um a um. Clicar
num apartamento mostra as áreas dele e deixa trocar de layout.
"""
from __future__ import division, print_function

import math

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import System
from System import TimeSpan
from System.Windows import FontWeights, Point, Size, SystemParameters, TextAlignment, Thickness
from System.Windows.Controls import Canvas, TextBlock
from System.Windows.Media import BrushConverter, FillRule, StreamGeometry, SweepDirection
from System.Windows.Shapes import Path
from System.Windows.Threading import DispatcherPriority, DispatcherTimer

from pyrevit import forms

import viab_acabamento as acab
import viab_geometria as geo
import viab_layout as lay
import viab_moveis as mv
import viab_pavimento as pavi
from viab_poligono import _dentro, centro

TINTA = '#FF24303C'
PAREDE = '#FF4A5058'
CORES_COMODO = {'sala': '#FFFFFFFF', 'quarto': '#FFFFF6E3', 'banho': '#FFE6F3FA'}
CORES_PECA = {u"Elevador": '#FFEDEDED', u"Escada": '#FFFFFFFF', u"Hall": '#FFFFFFFF', u"Shaft": '#FFC9B79C',
              u"Antecâmara": '#FFFFE9E0', u"Duto de entrada de ar": '#FF7FB3FF', u"Duto de saída de ar": '#FFFF9F7F'}
ACAB = (('pe_direito', u"Pé-direito", 2.30, 4.00, 1.0), ('pe_direito_banho', u"Pé-direito do banheiro", 2.30, 4.00, 1.0),
        ('reboco_int', u"Reboco de dentro", 0.5, 4.0, 0.01), ('reboco_ext', u"Reboco da fachada", 1.0, 6.0, 0.01),
        ('ceramica', u"Cerâmica", 0.5, 4.0, 0.01), ('contrapiso', u"Contrapiso", 2.5, 12.0, 0.01), ('piso', u"Piso", 0.5, 5.0, 0.01),
        ('rodape_alt', u"Altura do rodapé", 3.0, 30.0, 0.01))
LAJE = (u"Laje", 8, 40, 0.01)
# linhas do resumo do menu: (texto, tipos somados, unidade)
RESUMO = ((u"Pintura de parede", ('pintura', 'pintura_comum'), u"m²"), (u"Cerâmica de parede", ('ceramica_banho', 'ceramica_cozinha'), u"m²"),
          (u"Pintura externa", ('pintura_ext',), u"m²"), (u"Reboco interno e emboço", ('reboco', 'emboco'), u"m²"),
          (u"Piso área seca", ('piso_seco', 'piso_comum', 'piso_escada'), u"m²"),
          (u"Piso área molhada", ('piso_banho', 'piso_cozinha', 'piso_varanda'), u"m²"), (u"Forro e pintura de forro", ('forro',), u"m²"),
          (u"Rodapé", ('rodape',), u"m"))
LADO = 1000.0               # tamanho do desenho antes de ajustar na janela

XAML = u"""<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Pavimento Tipo: paredes e layout" Width="1480" Height="860" MinWidth="1100" MinHeight="600"
        ShowInTaskbar="False" WindowStartupLocation="CenterScreen" Background="White" FontSize="13">
  <Window.Resources>
    <Style TargetType="TextBox">
      <Setter Property="Height" Value="26"/>
      <Setter Property="Width" Value="60"/>
      <Setter Property="VerticalContentAlignment" Value="Center"/>
      <Setter Property="HorizontalContentAlignment" Value="Right"/>
    </Style>
    <Style x:Key="titulo" TargetType="TextBlock">
      <Setter Property="FontWeight" Value="Bold"/>
      <Setter Property="Margin" Value="0,16,0,4"/>
    </Style>
    <Style x:Key="nota" TargetType="TextBlock">
      <Setter Property="Foreground" Value="#FF5C6873"/>
      <Setter Property="FontSize" Value="11.5"/>
      <Setter Property="TextWrapping" Value="Wrap"/>
    </Style>
    <Style TargetType="DockPanel">
      <Setter Property="Margin" Value="0,2,0,2"/>
    </Style>
  </Window.Resources>
  <Grid Margin="16,12,16,14">
    <Grid.ColumnDefinitions><ColumnDefinition Width="310"/><ColumnDefinition Width="*"/><ColumnDefinition Width="290"/></Grid.ColumnDefinitions>
    <ScrollViewer VerticalScrollBarVisibility="Auto" Margin="0,0,16,0">
    <StackPanel Margin="0,0,8,0">
      <TextBlock x:Name="tx_predio" Style="{StaticResource nota}"/>
      <TextBlock Text="Planta esquemática" Style="{StaticResource titulo}"/>
      <ComboBox x:Name="cb_planta" Height="27" VerticalContentAlignment="Center"/>
      <TextBlock x:Name="tx_planta" Style="{StaticResource nota}" Margin="0,4,0,0"/>

      <TextBlock Text="Varandas" Style="{StaticResource titulo}"/>
      <DockPanel><TextBox x:Name="tb_varanda" DockPanel.Dock="Right"/><TextBlock Text="Profundidade (m)" VerticalAlignment="Center"/></DockPanel>
      <CheckBox x:Name="ck_fora" Content="Pra fora da torre, onde couber no recuo" Margin="0,4,0,2"/>
      <TextBlock x:Name="tx_varanda" Style="{StaticResource nota}"/>

      <TextBlock Text="Banheiro, medida interna (adotado)" Style="{StaticResource titulo}"/>
      <DockPanel><TextBox x:Name="tb_ban_l" DockPanel.Dock="Right"/><TextBlock Text="Largura (m)" VerticalAlignment="Center"/></DockPanel>
      <DockPanel><TextBox x:Name="tb_ban_c" DockPanel.Dock="Right"/><TextBlock Text="Comprimento (m)" VerticalAlignment="Center"/></DockPanel>
      <TextBlock Style="{StaticResource nota}" Text="Com menos de 1,30 m de largura a porta bate na pia."/>

      <TextBlock Text="Paredes e laje, em cm (adotado)" Style="{StaticResource titulo}"/>
      <DockPanel><TextBox x:Name="tb_externa" DockPanel.Dock="Right"/><TextBlock Text="Fachada" VerticalAlignment="Center"/></DockPanel>
      <DockPanel><TextBox x:Name="tb_divisa" DockPanel.Dock="Right"/><TextBlock Text="Entre apartamentos" VerticalAlignment="Center"/></DockPanel>
      <DockPanel><TextBox x:Name="tb_interna" DockPanel.Dock="Right"/><TextBlock Text="Dentro do apartamento" VerticalAlignment="Center"/></DockPanel>
      <DockPanel><TextBox x:Name="tb_laje" DockPanel.Dock="Right"/><TextBlock Text="Laje" VerticalAlignment="Center"/></DockPanel>
      <TextBlock x:Name="tx_osso" Style="{StaticResource nota}"/>

      <CheckBox x:Name="ck_acab" Content="Parede cebola e quantitativo" FontWeight="Bold" IsChecked="True" Margin="0,16,0,4"/>
      <StackPanel x:Name="sp_acab">
        <DockPanel><TextBox x:Name="tb_pe_direito" DockPanel.Dock="Right"/><TextBlock Text="Pé-direito (m)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_pe_direito_banho" DockPanel.Dock="Right"/><TextBlock Text="Pé-direito do banheiro (m)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_reboco_int" DockPanel.Dock="Right"/><TextBlock Text="Reboco de dentro (cm)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_reboco_ext" DockPanel.Dock="Right"/><TextBlock Text="Reboco da fachada (cm)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_ceramica" DockPanel.Dock="Right"/><TextBlock Text="Cerâmica com argamassa (cm)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_contrapiso" DockPanel.Dock="Right"/><TextBlock Text="Contrapiso (cm)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_piso" DockPanel.Dock="Right"/><TextBlock Text="Piso (cm)" VerticalAlignment="Center"/></DockPanel>
        <DockPanel><TextBox x:Name="tb_rodape_alt" DockPanel.Dock="Right"/><TextBlock Text="Altura do rodapé (cm)" VerticalAlignment="Center"/></DockPanel>
        <CheckBox x:Name="ck_cozinha" Content="Cerâmica na parede e no piso da cozinha" IsChecked="True" Margin="0,4,0,2"/>
        <TextBlock Style="{StaticResource nota}" Text="Tudo adotado. O banheiro leva cerâmica do piso ao teto; o resto leva pintura e rodapé."/>
      </StackPanel>
      <TextBlock x:Name="tx_erro" Foreground="#FFB3261E" TextWrapping="Wrap" Margin="0,8,0,0"/>
      <TextBlock x:Name="tx_alerta" Foreground="#FF8A5A00" TextWrapping="Wrap" Margin="0,4,0,0"/>
      <CheckBox x:Name="ck_moveis" Content="Colocar móveis e louças" IsChecked="True" Margin="0,12,0,0"/>

    </StackPanel>
    </ScrollViewer>

    <Grid Grid.Column="1">
      <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
      <StackPanel Margin="0,0,0,8">
        <TextBlock x:Name="tx_estado" FontWeight="Bold"/>
        <ProgressBar x:Name="pb" Height="4" Margin="0,5,0,0" BorderThickness="0" Foreground="#FF2E6B3E" Background="#FFE7ECF1"/>
      </StackPanel>
      <Border Grid.Row="1" BorderBrush="#FFD5DAE0" BorderThickness="1">
        <Viewbox x:Name="vb" Stretch="Uniform" Margin="8">
          <Canvas x:Name="cv" Background="White" Cursor="Hand"/>
        </Viewbox>
      </Border>
      <ScrollViewer Grid.Row="2" MaxHeight="120" VerticalScrollBarVisibility="Auto" Margin="0,8,0,0">
        <TextBlock x:Name="tx_lista" Foreground="#FF8A5A00" FontSize="12" TextWrapping="Wrap"/>
      </ScrollViewer>
    </Grid>

    <DockPanel Grid.Column="2" Margin="16,0,0,0" LastChildFill="True">
      <StackPanel DockPanel.Dock="Bottom" Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,10,0,0">
        <Button x:Name="bt_cancelar" Content="Cancelar" Width="95" Height="30" Margin="0,0,8,0" IsCancel="True"/>
        <Button x:Name="bt_ok" Content="Modelar no Revit" Width="150" Height="30"/>
      </StackPanel>
      <ScrollViewer VerticalScrollBarVisibility="Auto">
      <StackPanel>
      <Border BorderBrush="#FFD5DAE0" BorderThickness="1" Background="#FFF6F8FA" Padding="10,8,10,10" Margin="0,0,0,0">
        <StackPanel>
          <TextBlock x:Name="tx_apto" FontWeight="Bold" FontSize="15" TextWrapping="Wrap"/>
          <TextBlock x:Name="tx_comodos" TextWrapping="Wrap" Margin="0,4,0,0"/>
          <StackPanel x:Name="sp_opcao" Orientation="Horizontal" Margin="0,8,0,0">
            <Button x:Name="bt_ant" Content="&#9664;" Width="34" Height="28"/>
            <TextBlock x:Name="tx_opcao" Width="120" TextAlignment="Center" VerticalAlignment="Center" FontWeight="Bold"/>
            <Button x:Name="bt_prox" Content="&#9654;" Width="34" Height="28"/>
          </StackPanel>
          <TextBlock x:Name="tx_avisos" Foreground="#FF8A5A00" TextWrapping="Wrap" Margin="0,6,0,0"/>
        </StackPanel>
      </Border>
      <Border x:Name="bd_quant" BorderBrush="#FFD5DAE0" BorderThickness="1" Background="#FFF6F8FA" Padding="10,8,10,10" Margin="0,10,0,0">
        <StackPanel>
          <TextBlock x:Name="tx_quant_tit" FontWeight="Bold" TextWrapping="Wrap"/>
          <Grid Margin="0,4,0,0">
            <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
            <TextBlock x:Name="tx_quant"/>
            <TextBlock x:Name="tx_quant_v" Grid.Column="1" TextAlignment="Right"/>
          </Grid>
        </StackPanel>
      </Border>
      </StackPanel>
      </ScrollViewer>
    </DockPanel>
  </Grid>
</Window>"""

_conv = BrushConverter()
_pinceis = {}


def _pincel(cor):
    if cor not in _pinceis:
        _pinceis[cor] = _conv.ConvertFromString(cor)
    return _pinceis[cor]


def _rgb(c):
    return '#FF%02X%02X%02X' % tuple(c)


def _n(v, casas=2):
    return ((u"%." + str(casas) + u"f") % float(v)).replace(".", ",")


class MenuTipo(forms.WPFWindow):
    """predio: do viab_planta_revit. plantas: [(nome, função que lê e devolve as áreas)].

    limite: até onde a varanda pode avançar, ou None."""

    def __init__(self, predio, plantas, escolhida, limite):
        forms.WPFWindow.__init__(self, XAML, literal_string=True)
        self.predio, self.plantas, self.limite = predio, plantas, limite
        self.cfg, self.problemas = None, []
        self.resposta = None
        self.areas, self.aptos, self.sel = None, [], None
        self.fila, self.pecas = [], {}
        self.pronto = False
        try:
            self.Height = min(self.Height, SystemParameters.WorkArea.Height - 10)
            self.Width = min(self.Width, SystemParameters.WorkArea.Width - 10)
        except Exception:
            pass
        self.tx_predio.Text = u"%s\n%dº pavimento (tipo), de %s m², piso a piso de %s m." % (
            predio.get('nome', u''), predio['num_tipo'], _n(geo.area(predio['P'])), _n(predio['h_tipo']))
        for nome, _ in plantas:
            self.cb_planta.Items.Add(nome)
        self.cb_planta.SelectedIndex = escolhida
        c = lay.CFG_PADRAO
        self.tb_varanda.Text = _n(c['varanda'])
        self.tb_ban_l.Text, self.tb_ban_c.Text = _n(c['banheiro'][0]), _n(c['banheiro'][1])
        for k in ('externa', 'divisa', 'interna', 'laje'):
            getattr(self, 'tb_' + k).Text = _n(c['esp_' + k] * 100, 0)
        for k, _, _, _, f in ACAB:
            v = acab.ACAB_PADRAO[k] / f
            getattr(self, 'tb_' + k).Text = _n(v) if f == 1.0 else (u"%g" % round(v, 2)).replace(".", ",")
        self.ck_fora.IsChecked = limite is not None
        self.ck_fora.IsEnabled = limite is not None
        self.tx_varanda.Text = (
            u"Até %s m² por apartamento, a varanda não conta no coeficiente nem na taxa de ocupação (Decreto "
            u"2397/2023, arts. 14 e 19). A profundidade é adotada." % _n(lay.VARANDA_AREA_MAX, 0)) if limite is not None \
            else u"Não achei o recuo e os afastamentos desse lote, então a varanda entra no apartamento."

        self.espera = DispatcherTimer()
        self.espera.Interval = TimeSpan.FromMilliseconds(700)
        self.espera.Tick += self._recomecar
        self.espera_acab = DispatcherTimer()
        self.espera_acab.Interval = TimeSpan.FromMilliseconds(350)
        self.espera_acab.Tick += self._refazer_acab
        self.motor = DispatcherTimer(DispatcherPriority.Background)
        self.motor.Interval = TimeSpan.FromMilliseconds(15)
        self.motor.Tick += self._passo
        for k in ('varanda', 'ban_l', 'ban_c', 'externa', 'divisa', 'interna'):
            getattr(self, 'tb_' + k).TextChanged += self.mudou
        for k in ['laje'] + [x[0] for x in ACAB]:
            getattr(self, 'tb_' + k).TextChanged += self.mudou_acab
        self.ck_acab.Click += self.mudou_acab
        self.ck_cozinha.Click += self.mudou_acab
        self.ck_fora.Click += self.mudou
        self.cb_planta.SelectionChanged += self.trocou_planta
        self.ck_moveis.Click += self.redesenhar
        self.bt_ant.Click += self._girar_opcao(-1)
        self.bt_prox.Click += self._girar_opcao(1)
        self.cv.MouseLeftButtonDown += self.clicou
        self.bt_ok.Click += self.modelar
        self.Closed += self.fechou
        self.pronto = True
        self.trocou_planta(None, None)

    # --- entradas ---------------------------------------------------

    def fechou(self, sender, args):
        self.espera.Stop()
        self.espera_acab.Stop()
        self.motor.Stop()

    def trocou_planta(self, sender, args):
        if not self.pronto:
            return
        self.areas, self.sel = None, None
        try:
            self.areas = self.plantas[self.cb_planta.SelectedIndex][1]()
            self.tx_planta.Text = u""
        except ValueError as ex:
            self.tx_planta.Text = ex.args[0]
        self._recomecar(None, None)

    def mudou(self, sender, args):
        if not self.pronto:
            return
        self.motor.Stop()
        self.bt_ok.IsEnabled = False
        self.espera.Stop()
        self.espera.Start()

    def mudou_acab(self, sender, args):
        """Espera a pessoa parar de digitar pra refazer a conta."""
        if not self.pronto:
            return
        self.sp_acab.Visibility = System.Windows.Visibility.Visible if self.ck_acab.IsChecked else System.Windows.Visibility.Collapsed
        self.bt_ok.IsEnabled = False
        self.espera_acab.Stop()
        self.espera_acab.Start()

    def _refazer_acab(self, sender, args):
        """Acabamento e laje não mudam o layout: refaz só a conta, sem resolver os apartamentos de novo."""
        self.espera_acab.Stop()
        if self.cfg is None:                        # a medida da parede ou do banheiro está errada
            return
        self.cfg['acab'], erro = self.ler_acab()
        laje, erro_laje = self._ler_medida('laje', *LAJE)
        if laje is not None:
            self.cfg['esp_laje'] = laje
        self._conferir(erro_laje or erro)
        self._estado()

    def _conferir(self, erro):
        """Mostra o que está errado (não deixa modelar) e o que só vale um alerta."""
        h, laje = self.predio['h_tipo'], self.cfg['esp_laje']
        self.tx_erro.Text = erro or acab.conferir(self.cfg, h, laje) or u""
        self.tx_alerta.Text = u"" if self.tx_erro.Text else u"\n".join(acab.alertas(self.cfg, h, laje))

    def _ler_medida(self, k, nome, a, b, fator):
        """Devolve (medida em metros ou None, erro)."""
        x = geo.ler_numero(getattr(self, 'tb_' + k).Text)
        if x is None or not a - 1e-6 <= x <= b + 1e-6:
            casas = 0 if fator < 1 else 2
            return None, u"%s: usa de %s a %s%s." % (nome, _n(a, casas), _n(b, casas), u" cm" if fator < 1 else u" m")
        return x * fator, None

    def ler_acab(self):
        """Devolve (acabamentos ou None, erro)."""
        if not self.ck_acab.IsChecked:
            return None, None
        r = dict(acab.ACAB_PADRAO, cozinha=bool(self.ck_cozinha.IsChecked))
        for k, nome, a, b, fator in ACAB:
            x = geo.ler_numero(getattr(self, 'tb_' + k).Text)
            if x is None or not a - 1e-6 <= x <= b + 1e-6:
                casas = 2 if fator == 1.0 else 1
                return None, u"%s: usa de %s a %s%s." % (nome, _n(a, casas), _n(b, casas), u" m" if fator == 1.0 else u" cm")
            r[k] = x * fator
        return r, None

    def ler(self):
        """Devolve (cfg, erro)."""
        lim = (('varanda', u"Profundidade da varanda", lay.VARANDA_MIN, 2.0, 1.0),
               ('ban_l', u"Largura do banheiro", 1.30, 2.5, 1.0), ('ban_c', u"Comprimento do banheiro", 1.90, 3.5, 1.0),
               ('externa', u"Parede da fachada", 10, 40, 0.01), ('divisa', u"Parede entre apartamentos", 10, 30, 0.01),
               ('interna', u"Parede de dentro", 7, 20, 0.01), ('laje',) + LAJE)
        cfg, v = dict(lay.CFG_PADRAO), {}
        for x in lim:
            v[x[0]], erro = self._ler_medida(*x)
            if erro:
                return None, erro
        cfg.update(varanda=v['varanda'], banheiro=(min(v['ban_l'], v['ban_c']), max(v['ban_l'], v['ban_c'])),
                   esp_externa=v['externa'], esp_divisa=v['divisa'], esp_interna=v['interna'],
                   esp_laje=v['laje'], divisas=pavi.divisas(self.predio))
        cfg['acab'], erro = self.ler_acab()
        return cfg, erro

    # --- conta, um apartamento por vez ------------------------------

    def _recomecar(self, sender, args):
        self.espera.Stop()
        self.espera_acab.Stop()
        self.motor.Stop()
        self.cfg, erro = self.ler()
        if self.cfg is not None:                    # acabamento errado não trava a prévia, só o botão
            self._conferir(erro)
            erro = None
        else:
            self.tx_erro.Text, self.tx_alerta.Text = erro, u""
        self.aptos, self.fila = [], []
        self.bt_ok.IsEnabled = False
        if erro or self.areas is None:
            self.tx_estado.Text = u"Sem prévia"
            self.tx_lista.Text = u""
            self.cv.Children.Clear()
            self._painel()
            return
        P = self.predio['P']
        self.ctx = pavi.contexto(P, self.limite, bool(self.ck_fora.IsChecked))
        for i, ap in enumerate(pavi.montar_aptos(self.areas, P, self.cfg)):
            self.aptos.append({'ap': ap, 'ops': None, 'op': 0, 'g': None, 'dados': self.areas['aptos'][i]})
        self.fila = list(range(len(self.aptos)))
        self.pb.Maximum = len(self.aptos)
        self.redesenhar(None, None)
        self._painel()
        self._estado()
        self.motor.Start()

    def _passo(self, sender, args):
        self.motor.Stop()
        if self.fila:
            i = self.fila.pop(0)
            a = self.aptos[i]
            a['ops'] = lay.resolver(a['ap'], self.ctx)
            self._escolher(i, 0)
            if self.sel == i:
                self._painel()
        self._estado()
        if self.fila:
            self.motor.Start()

    def _escolher(self, i, op):
        a = self.aptos[i]
        a['op'] = op
        a['g'] = lay.montar(a['ap'], a['ops'][op]) if a['ops'] else None
        self._desenhar_apto(i)

    def _estado(self):
        n, falta = len(self.aptos), len(self.fila)
        self.pb.Value = n - falta
        if falta:
            self.tx_estado.Text = u"Montando os layouts: %d de %d apartamentos" % (n - falta, n)
        else:
            self.tx_estado.Text = u"%d apartamentos prontos. Clica num deles pra ver as áreas e trocar o layout." % n
        self.bt_ok.IsEnabled = not falta and n > 0 and not self.tx_erro.Text
        self._quantitativo(not falta and n > 0)
        l = [u"!  " + t for t in self.problemas]
        for i, a in enumerate(self.aptos):
            if a['ops'] is None:
                continue
            av = a['g']['avisos'] if a['g'] else [u"não coube um layout com as regras, vai só o contorno"]
            if av:
                l.append(u"!  %s: %s" % (self._num(i), u"; ".join(av)))
        self.tx_lista.Text = u"\n".join(l)

    def _quantitativo(self, pronto):
        """Resumo das quantidades do pavimento, com os layouts escolhidos."""
        vis = System.Windows.Visibility
        a = self.cfg.get('acab') if self.cfg else None
        self.tx_osso.Text = u"" if not a else u"Espessura já com reboco. Osso: fachada %s, entre apartamentos %s e dentro %s cm." % tuple(
            (u"%.1f" % (acab.osso(self.cfg, t)[0] * 100)).rstrip("0").rstrip(".").replace(".", ",") for t in ('externa', 'divisa', 'interna'))
        self.bd_quant.Visibility = vis.Visible if a and pronto and not self.tx_erro.Text else vis.Collapsed
        self.problemas = []
        if not pronto or self.tx_erro.Text:
            return
        pav = pavi.montar(self.areas, self.predio['P'], self.cfg, self._layouts(), self.predio['h_tipo'], False)
        self.problemas = [t for t in pav.problemas if u"sem layout" not in t]      # esse já aparece no apartamento
        if self.bd_quant.Visibility != vis.Visible:
            return
        s = acab.calcular(pav, self.areas, self.predio['P'], self.cfg, self.predio['h_tipo'], self.cfg['esp_laje']).somar()
        self.tx_quant_tit.Text = u"Quantitativo aproximado de 1 pavimento"
        self.tx_quant.Text = u"\n".join(t for t, _, _ in RESUMO)
        self.tx_quant_v.Text = u"\n".join(u"%s %s" % (_n(sum(s.get(k, 0.0) for k in ks), 0), un) for _, ks, un in RESUMO)

    def _layouts(self):
        return [(a['ap'], a['ops'][a['op']] if a['ops'] else None) for a in self.aptos]

    def _num(self, i):
        return u"%d%02d" % (self.predio['num_tipo'], i + 1)

    # --- apartamento escolhido --------------------------------------

    def clicou(self, sender, args):
        p = args.GetPosition(self.cv)
        q = ((p.X - self.ox) / self.esc, (self.oy - p.Y) / self.esc)
        for i, a in enumerate(self.aptos):
            if _dentro(q, a['dados']['pol']):
                self.sel = i
                self._painel()
                self._contorno_sel()
                return

    def _girar_opcao(self, d):
        def f(sender, args):
            if self.sel is None or not self.aptos[self.sel]['ops']:
                return
            a = self.aptos[self.sel]
            self._escolher(self.sel, (a['op'] + d) % len(a['ops']))
            self._painel()
            self._estado()
        return f

    def _painel(self):
        tem = self.sel is not None and self.sel < len(self.aptos)
        vis = System.Windows.Visibility
        self.sp_opcao.Visibility = vis.Collapsed
        self.tx_avisos.Text = u""
        if not tem:
            self.tx_apto.Text = u"Nenhum apartamento escolhido"
            self.tx_comodos.Text = u"Clica num apartamento da planta."
            return
        a = self.aptos[self.sel]
        self.tx_apto.Text = u"%s: %s, %s m²" % (self._num(self.sel), a['dados']['nome_tipo'], _n(a['dados']['area'], 1))
        if a['g'] is None:
            self.tx_comodos.Text = u"Calculando..." if a['ops'] is None else u"Sem layout."
            return
        l = [u"%s: %s m²" % (c['nome'], _n(c['area'], 1)) for c in a['g']['comodos']]
        l.append(u"Varanda: %s m²" % _n(a['g']['varanda']['area'], 1))
        self.tx_comodos.Text = u"\n".join(l)
        self.tx_avisos.Text = u"\n".join(a['g']['avisos'])
        if len(a['ops']) > 1:
            self.sp_opcao.Visibility = vis.Visible
            self.tx_opcao.Text = u"Layout %d de %d" % (a['op'] + 1, len(a['ops']))

    # --- desenho ----------------------------------------------------

    def _f(self, p):
        return Point(self.ox + self.esc * p[0], self.oy - self.esc * p[1])

    def _forma(self, figuras, cor, traco=None, esp=0.0, arcos=(), circulos=(), fechado=True):
        """Uma forma só com vários contornos: bem mais leve que uma pra cada."""
        g = StreamGeometry()
        g.FillRule = FillRule.Nonzero
        s = g.Open()
        for pts in figuras:
            s.BeginFigure(self._f(pts[0]), cor is not None, fechado)
            for p in pts[1:]:
                s.LineTo(self._f(p), True, False)
        for p, q, r in arcos:
            s.BeginFigure(self._f(p), False, False)
            a, b = self._f(p), self._f(q)
            s.ArcTo(b, Size(r * self.esc, r * self.esc), 0.0, False, SweepDirection.Clockwise, True, False)
        for x, y, r in circulos:
            a, b = self._f((x - r, y)), self._f((x + r, y))
            t = Size(r * self.esc, r * self.esc)
            s.BeginFigure(a, cor is not None, True)
            s.ArcTo(b, t, 0.0, False, SweepDirection.Clockwise, True, False)
            s.ArcTo(a, t, 0.0, False, SweepDirection.Clockwise, True, False)
        s.Close()
        g.Freeze()
        p = Path()
        p.Data = g
        if cor:
            p.Fill = _pincel(cor)
        if traco:
            p.Stroke = _pincel(traco)
            p.StrokeThickness = esp
        p.IsHitTestVisible = False
        return p

    def _texto(self, p, s, tam, negrito=False, cor=TINTA):
        t = TextBlock()
        t.Text = s
        t.FontSize = tam
        t.Foreground = _pincel(cor)
        t.TextAlignment = TextAlignment.Center
        t.IsHitTestVisible = False
        if negrito:
            t.FontWeight = FontWeights.Bold
        t.Measure(Size(1000.0, 1000.0))
        a = self._f(p)
        Canvas.SetLeft(t, a.X - t.DesiredSize.Width / 2.0)
        Canvas.SetTop(t, a.Y - t.DesiredSize.Height / 2.0)
        return t

    def redesenhar(self, sender, args):
        self.cv.Children.Clear()
        self.pecas = {}
        self.marca = None
        if not self.areas:
            return
        P = self.predio['P']
        f = max(self.cfg['varanda'], 1.2) + 0.3
        x0, x1 = min(p[0] for p in P) - f, max(p[0] for p in P) + f
        y0, y1 = min(p[1] for p in P) - f - 0.9, max(p[1] for p in P) + f
        self.esc = LADO / max(x1 - x0, y1 - y0)
        self.cv.Width, self.cv.Height = self.esc * (x1 - x0), self.esc * (y1 - y0)
        self.ox, self.oy = -self.esc * x0, self.esc * y1
        por = self.cv.Children.Add
        por(self._forma([P], '#FFF1F4F7', TINTA, 1.5))
        por(self._forma(self.areas['corredor'], '#FFFAFAFA'))
        if self.areas['sobras']:
            por(self._forma(self.areas['sobras'], '#FFDDDDDD'))
        por(self._forma([self.areas['nucleo']], PAREDE))
        for nome, pol in self.areas['pecas']:
            por(self._forma([pol], CORES_PECA[nome]))
            if nome == u"Elevador":
                por(self._forma([(pol[0], pol[2]), (pol[1], pol[3])], None, '#FF5C6873', 0.7, fechado=False))
            elif nome in (u"Escada", u"Antecâmara"):
                por(self._texto(centro(pol), nome, 11))
        vs = [v for v in self.areas['vaos'] if 'apto' not in v]
        por(self._forma([(v['p'], v['q']) for v in vs], None, '#FFFFFFFF', 6.0, fechado=False))
        fs = [(v['dobra'], v['folha']) for v in vs if v['folha']]
        if fs:
            por(self._forma(fs, None, '#FFB3261E', 1.4, fechado=False))
        por(self._texto(((x0 + x1) / 2.0, y0 + 0.45), u"FRENTE DO LOTE", 13, True, '#FF5C6873'))
        for i in range(len(self.aptos)):
            self._desenhar_apto(i)

    def _desenhar_apto(self, i):
        for e in self.pecas.get(i, ()):
            self.cv.Children.Remove(e)
        a = self.aptos[i]
        ap, g = a['ap'], a['g']
        es = [self._forma([ap.dados['pol']], PAREDE, TINTA, 0.8), self._forma([ap.I], '#FFFFFFFF')]
        c = centro(ap.dados['pol'])
        if g is None:
            txt = u"%s\n%s\n%s" % (self._num(i), a['dados']['nome_tipo'], u"..." if a['ops'] is None else u"sem layout")
            es.append(self._texto(c, txt, 12, False, '#FF8A939C' if a['ops'] is None else '#FFB3261E'))
        else:
            es += self._layout(ap, g)
            n = ap.entrada
            es.append(self._texto((n['m'][0] - n['n'][0] * 0.42, n['m'][1] - n['n'][1] * 0.42), self._num(i), 11, True))
        for e in es:
            self.cv.Children.Add(e)
        self.pecas[i] = es
        self._contorno_sel()

    def _contorno_sel(self):
        if self.marca is not None:
            self.cv.Children.Remove(self.marca)
            self.marca = None
        if self.sel is not None and self.sel < len(self.aptos):
            self.marca = self._forma([self.aptos[self.sel]['dados']['pol']], None, '#FF0B6BCB', 4.0)
            self.cv.Children.Add(self.marca)

    def _layout(self, ap, g):
        cfg = self.cfg
        es = []
        for tipo in ('quarto', 'banho'):
            ps = [c['pol'] for c in g['comodos'] if c['tipo'] == tipo]
            if ps:
                es.append(self._forma(ps, CORES_COMODO[tipo]))
        v = g['varanda']
        es.append(self._forma([v['pol']], '#FFE3F2DD'))
        es.append(self._forma(v['guarda'], None, '#FF2E6B3E', 2.0, fechado=False))
        ws = [(p, q, cfg['esp_interna']) for p, q in g['paredes']] + [(p, q, cfg['esp_externa']) for p, q in v['paredes']]
        if ws:
            es.append(self._forma([_faixa(p, q, e) for p, q, e in ws], PAREDE))
        # móveis: uma forma por camada e cor
        if self.ck_moveis.IsChecked:
            camadas = {}
            for m in g['moveis']:
                rs, cs = mv.tracos(m['chave'], m['larg'], m['prof'])
                t = math.radians(m['ang'])
                co, si = math.cos(t), math.sin(t)

                def f(x, y):
                    return (m['x'] + x * co - y * si, m['y'] + x * si + y * co)
                for k, ((x0, y0, x1, y1), cor) in enumerate(rs):
                    camadas.setdefault((k, cor), ([], []))[0].append([f(x0, y0), f(x1, y0), f(x1, y1), f(x0, y1)])
                for k, ((x, y, r), cor) in enumerate(cs):
                    p = f(x, y)
                    camadas.setdefault((90 + k, cor), ([], []))[1].append((p[0], p[1], r))
            for k in sorted(camadas):
                rs, cs = camadas[k]
                es.append(self._forma(rs, _rgb(k[1]), '#FF5C6873', 0.5, (), cs))
        # portas e janelas
        vaos, folhas, arcos, janelas = [], [], [], []
        for p in g['portas']:
            c, l, n = p['c'], p['larg'], p['abre']
            d = p['dobradica']
            if p['tipo'] == 'entrada' and ap.dados.get('dobradica'):
                d = pavi._para(c, ap.dados['dobradica'])
            e = cfg['esp_divisa'] if p['tipo'] == 'entrada' else cfg['esp_interna']
            h = (c[0] + d[0] * l / 2, c[1] + d[1] * l / 2)
            z = (c[0] - d[0] * l / 2, c[1] - d[1] * l / 2)
            b = (h[0] + n[0] * l, h[1] + n[1] * l)
            vaos.append(_faixa(h, z, e + 0.02))
            folhas.append((h, b))
            # o arco sai sempre no sentido horário da tela
            giro = d[0] * n[1] - d[1] * n[0]
            arcos.append((z, b, l) if giro < 0 else (b, z, l))
        for w in g['janelas'] + [dict(v['porta'])]:
            t = (-w['n'][1], w['n'][0])
            l = w['larg'] / 2.0
            janelas.append(_faixa((w['c'][0] - t[0] * l, w['c'][1] - t[1] * l), (w['c'][0] + t[0] * l, w['c'][1] + t[1] * l),
                                  cfg['esp_externa']))
        es.append(self._forma(vaos, '#FFFFFFFF'))
        es.append(self._forma(folhas, None, '#FFB3261E', 1.2, arcos, (), False))
        es.append(self._forma(janelas, '#FF9AD4EE', '#FF1B6F96', 0.8))
        return es

    # --- saída ------------------------------------------------------

    def modelar(self, sender, args):
        self.resposta = {'planta': self.cb_planta.SelectedIndex, 'areas': self.areas, 'cfg': self.cfg,
                         'moveis': bool(self.ck_moveis.IsChecked),
                         'layouts': self._layouts()}
        self.Close()


def _faixa(p, q, e):
    L = math.hypot(q[0] - p[0], q[1] - p[1])
    nx, ny = -(q[1] - p[1]) / L * e / 2.0, (q[0] - p[0]) / L * e / 2.0
    return [(p[0] + nx, p[1] + ny), (q[0] + nx, q[1] + ny), (q[0] - nx, q[1] - ny), (p[0] - nx, p[1] - ny)]


def pedir(predio, plantas, escolhida, limite):
    """Abre o menu. Devolve as escolhas ou None se cancelar."""
    w = MenuTipo(predio, plantas, escolhida, limite)
    w.show_dialog()
    return w.resposta
