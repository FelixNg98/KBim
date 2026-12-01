# -*- coding: utf-8 -*-
"""Reusable WPF UserControl components for Host Inspector V3 Dashboard cards and charts."""

try:
    from System.Collections.ObjectModel import ObservableCollection
    from System.Windows.Markup import XamlReader
    from System.Windows.Media import BrushConverter
except ImportError:
    ObservableCollection = None
    XamlReader = None
    BrushConverter = None

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


_BRUSH_CONV = BrushConverter() if BrushConverter is not None else None


def brush_from_hex(hex_str):
    if _BRUSH_CONV is None:
        return None
    return _BRUSH_CONV.ConvertFromString(hex_str)


_SUMMARY_CARD_XAML = u"""
<UserControl xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
             Margin="0,0,8,0">
    <Border x:Name="CardBorder"
            Background="{DynamicResource BgSurfaceBrush}"
            BorderBrush="{DynamicResource BorderMainBrush}"
            BorderThickness="1"
            CornerRadius="6"
            Padding="10,8">
        <Grid>
            <Grid.RowDefinitions>
                <RowDefinition Height="3"/>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
            </Grid.RowDefinitions>
            <Border x:Name="AccentStripe"
                    Grid.Row="0"
                    Background="#2563EB"
                    CornerRadius="2"
                    Margin="0,0,0,6"/>
            <TextBlock x:Name="CardTitleText"
                       Grid.Row="1"
                       Text="METRIC"
                       FontSize="10.5"
                       FontWeight="SemiBold"
                       Foreground="{DynamicResource TextSecondaryBrush}"
                       TextTrimming="CharacterEllipsis"/>
            <TextBlock x:Name="CardValueText"
                       Grid.Row="2"
                       Text="0"
                       FontSize="20"
                       FontWeight="Bold"
                       Foreground="{DynamicResource TextPrimaryBrush}"
                       Margin="0,2,0,1"/>
            <TextBlock x:Name="CardSubText"
                       Grid.Row="3"
                       Text=""
                       FontSize="10"
                       Foreground="{DynamicResource TextMutedBrush}"
                       TextTrimming="CharacterEllipsis"/>
        </Grid>
    </Border>
</UserControl>
"""


_CHART_CARD_XAML = u"""
<UserControl xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml">
    <Border Background="{DynamicResource BgSurfaceBrush}"
            BorderBrush="{DynamicResource BorderMainBrush}"
            BorderThickness="1"
            CornerRadius="6"
            Padding="12,9"
            Margin="4">
        <Grid>
            <Grid.RowDefinitions>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="*"/>
            </Grid.RowDefinitions>
            <DockPanel Grid.Row="0" Margin="0,0,0,6">
                <TextBlock x:Name="ChartTitleText"
                           Text="Distribution"
                           FontSize="12.5"
                           FontWeight="Bold"
                           Foreground="{DynamicResource TextPrimaryBrush}"/>
                <TextBlock x:Name="ChartSubtitleText"
                           Text=""
                           FontSize="11"
                           Foreground="{DynamicResource TextMutedBrush}"
                           HorizontalAlignment="Right"
                           DockPanel.Dock="Right"/>
            </DockPanel>
            <ScrollViewer Grid.Row="1"
                          VerticalScrollBarVisibility="Auto"
                          HorizontalScrollBarVisibility="Disabled"
                          MaxHeight="118">
                <ItemsControl x:Name="BarsItemsControl">
                    <ItemsControl.ItemTemplate>
                        <DataTemplate>
                            <Grid Margin="0,2">
                                <Grid.ColumnDefinitions>
                                    <ColumnDefinition Width="138"/>
                                    <ColumnDefinition Width="*"/>
                                    <ColumnDefinition Width="78"/>
                                </Grid.ColumnDefinitions>
                                <TextBlock Grid.Column="0"
                                           Text="{Binding Label}"
                                           FontSize="11"
                                           Foreground="{DynamicResource TextSecondaryBrush}"
                                           VerticalAlignment="Center"
                                           TextTrimming="CharacterEllipsis"
                                           ToolTip="{Binding Label}"/>
                                <Border Grid.Column="1"
                                        Background="{DynamicResource BgSubtleBrush}"
                                        CornerRadius="3"
                                        Height="11"
                                        Margin="6,0"
                                        VerticalAlignment="Center">
                                    <Border Width="{Binding BarWidth}"
                                            Background="{Binding AccentHex}"
                                            CornerRadius="3"
                                            HorizontalAlignment="Left"/>
                                </Border>
                                <TextBlock Grid.Column="2"
                                           Text="{Binding CountText}"
                                           FontSize="10.5"
                                           FontWeight="SemiBold"
                                           Foreground="{DynamicResource TextPrimaryBrush}"
                                           HorizontalAlignment="Right"
                                           VerticalAlignment="Center"/>
                            </Grid>
                        </DataTemplate>
                    </ItemsControl.ItemTemplate>
                </ItemsControl>
            </ScrollViewer>
        </Grid>
    </Border>
</UserControl>
"""


class SummaryMetricCard(object):
    """Wrapper around a reusable WPF UserControl displaying a Dashboard summary KPI."""

    def __init__(self, title, accent_hex=u"#2563EB", subtitle=u""):
        self.control = XamlReader.Parse(_SUMMARY_CARD_XAML)
        self._accent = self.control.FindName("AccentStripe")
        self._title = self.control.FindName("CardTitleText")
        self._value = self.control.FindName("CardValueText")
        self._sub = self.control.FindName("CardSubText")

        self._title.Text = to_text(title)
        self._sub.Text = to_text(subtitle)
        self._accent.Background = brush_from_hex(accent_hex)

    def update(self, value, subtitle=None):
        self._value.Text = to_text(value)
        if subtitle is not None:
            self._sub.Text = to_text(subtitle)


class DistributionChartCard(object):
    """Wrapper around a reusable WPF UserControl rendering horizontal bar distributions."""

    def __init__(self, title, subtitle=u""):
        self.control = XamlReader.Parse(_CHART_CARD_XAML)
        self._title = self.control.FindName("ChartTitleText")
        self._subtitle = self.control.FindName("ChartSubtitleText")
        self._items_ctrl = self.control.FindName("BarsItemsControl")
        self._collection = ObservableCollection[object]()
        self._items_ctrl.ItemsSource = self._collection

        self._title.Text = to_text(title)
        self._subtitle.Text = to_text(subtitle)

    def set_items(self, chart_items, subtitle=None):
        self._collection.Clear()
        for item in chart_items or []:
            self._collection.Add(item)
        if subtitle is not None:
            self._subtitle.Text = to_text(subtitle)
