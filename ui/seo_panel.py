#!/usr/bin/env python3
"""
SEO Analyzer Pro - Main UI Panel
Panel completo con 17 tabs funcionales
"""

from seo_analyzer_i18n import tr
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTextEdit, QTabWidget, QTableWidget, QTableWidgetItem,
    QProgressBar, QGroupBox, QScrollArea, QFrame, QLineEdit,
    QComboBox, QSpinBox, QCheckBox, QMessageBox, QFileDialog, QHeaderView
)
from PySide6.QtCore import Qt, Signal, Slot, QThread, QSize
from PySide6.QtGui import QFont, QColor, QIcon
import sys
import os
from typing import Dict, Any, Optional

# Add parent directory to path
plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if plugin_dir not in sys.path:
    sys.path.insert(0, plugin_dir)

from core.analysis_coordinator import AnalysisCoordinator
from core.tier_manager import TierManager
from exporters.json_exporter import JSONExporter
from exporters.csv_exporter import CSVExporter
from exporters.pdf_exporter import PDFExporter
from exporters.report_builder import REPORT_FORMATS, build_report, default_filename
from exporters.report_builder import save_report as write_report

# Base de paneles del navegador: colores del tema activo y botones-icono temáticos
try:
    from base_panel import BasePanel, ICONS_AVAILABLE, resolve_icon_path, build_strip_icon
except ImportError:
    ICONS_AVAILABLE = False
    resolve_icon_path = build_strip_icon = None

    class BasePanel(QWidget):
        """Respaldo mínimo cuando el plugin se carga fuera de Katphi"""

        def __init__(self, parent=None):
            super().__init__(parent)

        def get_theme_colors(self) -> dict:
            return {
                "surface_0": "#1A1A1A", "surface_1": "#222222", "surface_hover": "#303030",
                "border": "rgba(255,255,255,0.08)", "text_primary": "#F0F0F0",
                "text_secondary": "#A0A0A0", "accent": "#4B9EFF",
                "accent_subtle": "rgba(75,158,255,0.12)", "success": "#3FB950",
                "warning": "#D29922", "error": "#F85149", "selected": "#303030",
                "card_bg": "#222222",
            }

        def _apply_base_theme(self):
            self.setStyleSheet("")

        def _on_theme_changed(self, theme_name):
            self._apply_base_theme()

        def _register_tab_icon(self, index: int, icon_name: str) -> None:
            pass

        def create_icon_button(self, icon_name, tooltip, callback=None, size=34, icon_size=18):
            btn = QPushButton(QIcon(f"icons/{icon_name}.svg"), "")
            btn.setToolTip(tooltip)
            btn.setFixedSize(size, size)
            if callback:
                btn.clicked.connect(callback)
            return btn


_STOPWORDS = set("""
a al algo algún alguna algunas alguno algunos ante antes aquel aquella aquellas aquellos aqui aquí así aun aún
cada como cómo con contra cual cuál cuales cuando cuándo de del desde donde dónde durante e el él ella ellas
ellos en entre era eran es esa esas ese eso esos esta está están estas este esto estos fue fueron ha han
hasta hay la las le les lo los más mas me mi mis mucho muy nada ni no nos nosotros o os otra otras otro
otros para pero poco por porque que qué quien quién se sea ser si sí sin sobre su sus también tan tanto te
ti tiene tienen todo todos tu tus un una unas uno unos usted ustedes y ya yo puede pueden ver más hace
the and for are but not you all any can had her was one our out has have him his how its may new now old
see two way who did get let put say she too use that this with from they will would there their what about
which when your more been were into than them then these some could other only also just like over such
our here most very after where while those being both each few nor off own same should through under until
""".split())


def extract_keywords(html: str, limits: dict = None) -> list:
    """Descubre palabras clave (1-3 palabras) en el texto visible de la página.

    Devuelve una lista de dicts ordenada por apariciones:
    keyword, type, count, density (% sobre el total de palabras), in_key_tags.
    """
    import re
    from collections import Counter
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", 'html.parser')
    title = soup.title.get_text(" ") if soup.title else ""
    h1 = " ".join(h.get_text(" ") for h in soup.find_all('h1'))
    desc_tag = soup.find('meta', attrs={'name': 'description'})
    description = desc_tag.get('content', '') if desc_tag else ""
    for tag in soup(['script', 'style', 'noscript', 'template', 'svg', 'iframe']):
        tag.decompose()

    word_re = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", re.UNICODE)
    # Palabras completas: "seo" no debe coincidir dentro de "deseo"
    key_text = " " + " ".join(word_re.findall(f"{title} {h1} {description}".lower())) + " "
    blocks = [word_re.findall(s.lower()) for s in soup.stripped_strings]
    total_words = sum(len(b) for b in blocks)
    if not total_words:
        return []

    def valid(word):
        return len(word) >= 3 and word not in _STOPWORDS

    counters = {1: Counter(), 2: Counter(), 3: Counter()}
    for words in blocks:
        for n in (1, 2, 3):
            for i in range(len(words) - n + 1):
                gram = words[i:i + n]
                # Las frases no pueden empezar ni acabar en stopword
                if valid(gram[0]) and valid(gram[-1]):
                    counters[n][" ".join(gram)] += 1

    type_names = {1: tr("palabra"), 2: tr("frase (2)"), 3: tr("frase (3)")}
    # Cupo por tipo para que las frases no queden tapadas por las palabras sueltas
    limits = limits or {1: 60, 2: 25, 3: 15}
    keywords = []
    for n, counter in counters.items():
        # Solo cuenta como palabra clave si se repite
        top = [(kw, c) for kw, c in counter.most_common() if c >= 2][:limits[n]]
        for kw, count in top:
            keywords.append({
                "keyword": kw,
                "type": type_names[n],
                "count": count,
                "density": round(count * n * 100 / total_words, 2),
                "in_key_tags": f" {kw} " in key_text,
            })
    keywords.sort(key=lambda k: (k["count"], k["in_key_tags"]), reverse=True)
    return keywords


class AnalysisWorker(QThread):
    """Worker thread for running analysis"""
    finished = Signal(dict)
    error = Signal(str)
    
    def __init__(self, coordinator, html, url):
        super().__init__()
        self.coordinator = coordinator
        self.html = html
        self.url = url
    
    def run(self):
        try:
            results = self.coordinator.analyze(self.html, self.url)
            self.finished.emit(results)
        except Exception as e:
            self.error.emit(str(e))


class SEOAnalyzerPanel(BasePanel):
    """Panel principal de SEO Analyzer Pro con 17 tabs funcionales"""

    analysis_requested = Signal(str)

    # (icono, título) de cada pestaña, en orden
    TAB_ICONS = [
        "chart", "tag", "heading", "image", "link", "zap", "code", "accessibility",
        "edit", "smartphone", "lock", "share", "diagnostics", "lightbulb", "trending",
        "ide_save", "ide_gear",
    ]

    def __init__(self, parent=None, coordinator=None, tier_manager=None):
        super().__init__(parent)
        self.parent = parent
        self.tier_manager = tier_manager or TierManager("free")
        self.coordinator = coordinator or AnalysisCoordinator(tier_manager=self.tier_manager)
        self.current_results = {}
        self.current_keywords = []
        self.current_url = ""
        self.current_html = ""

        self._setup_ui()
        self._apply_base_theme()
        self._connect_signals()

    def setup_ui(self):
        """BasePanel llama a esto en su __init__; la UI se construye en _setup_ui"""
        pass

    # === THEME ===

    def _apply_base_theme(self):
        """Estilo base de Katphi + reglas propias del panel SEO, todo con tokens del tema"""
        super()._apply_base_theme()
        c = self.get_theme_colors()
        self.setStyleSheet(self.styleSheet() + f"""
            QLabel {{ background: transparent; }}
            QLabel#seoTitle {{
                font-size: 11px; font-weight: 600; letter-spacing: 0.8px;
                color: {c['text_secondary']};
            }}
            QLabel#seoBadge {{
                font-size: 10px; font-weight: 600; letter-spacing: 0.6px;
                color: {c['accent']}; background: {c['accent_subtle']};
                border-radius: 4px; padding: 1px 6px;
            }}
            QLabel#seoSection {{
                font-size: 10px; font-weight: 600; letter-spacing: 0.8px;
                color: {c['text_secondary']}; padding: 8px 0px 2px 0px;
            }}
            QLabel#seoStatus {{ font-size: 11px; color: {c['text_secondary']}; padding: 2px 0px; }}
            QLabel#seoStatus[level="ok"] {{ color: {c['success']}; }}
            QLabel#seoStatus[level="busy"] {{ color: {c['accent']}; }}
            QLabel#seoStatus[level="warn"] {{ color: {c['warning']}; }}
            QLabel#seoStatus[level="error"] {{ color: {c['error']}; }}
            QFrame#seoCard {{
                background: {c['card_bg']};
                border: 1px solid {c['border']};
                border-radius: 6px;
            }}
            QLabel#seoCardValue {{ font-size: 22px; font-weight: 600; color: {c['text_primary']}; }}
            QLabel#seoCardCaption {{
                font-size: 10px; font-weight: 600; letter-spacing: 0.6px; color: {c['text_secondary']};
            }}
            QLabel[level="good"], QLabel#seoCardValue[level="good"] {{ color: {c['success']}; }}
            QLabel[level="warn"], QLabel#seoCardValue[level="warn"] {{ color: {c['warning']}; }}
            QLabel[level="bad"], QLabel#seoCardValue[level="bad"] {{ color: {c['error']}; }}
            QLabel[level="info"], QLabel#seoCardValue[level="info"] {{ color: {c['accent']}; }}
            QTableWidget {{
                background: transparent;
                alternate-background-color: {c['surface_1']};
                color: {c['text_primary']};
                border: 1px solid {c['border']};
                border-radius: 6px;
                gridline-color: transparent;
                font-size: 12px;
                selection-background-color: {c['selected']};
                selection-color: {c['text_primary']};
            }}
            QTableWidget::item {{ padding: 2px 6px; border: none; }}
            QHeaderView::section {{
                background: {c['surface_0']};
                color: {c['text_secondary']};
                border: none;
                border-bottom: 1px solid {c['border']};
                padding: 4px 6px;
                font-size: 10px; font-weight: 600;
            }}
            QTableCornerButton::section {{ background: {c['surface_0']}; border: none; }}
            QTextEdit {{ font-size: 12px; }}
            QLineEdit {{ min-height: 24px; }}
        """)

    def _on_theme_changed(self, theme_name):
        super()._on_theme_changed(theme_name)
        # Los colores de las celdas se fijan al rellenar: repintar con el tema nuevo
        if self.current_results:
            self._render_results(self.current_results)

    def _theme_icon(self, icon_name: str, size: int = 14) -> QIcon:
        """Icono SVG teñido con el color secundario del tema"""
        if ICONS_AVAILABLE:
            path = resolve_icon_path(icon_name)
            if path:
                return build_strip_icon(path, self.get_theme_colors()["text_secondary"], QSize(size, size))
        return QIcon()

    def _set_level(self, widget: QWidget, prop: str, level: str):
        """Cambia una propiedad dinámica usada por la hoja de estilos y la re-aplica"""
        widget.setProperty(prop, level)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _set_status(self, text: str, level: str = ""):
        self.status_label.setText(text)
        self._set_level(self.status_label, "level", level)
    
    def _set_export_status(self, text: str, level: str = ""):
        self.export_status.setText(text)
        self._set_level(self.export_status, "level", level)

    @staticmethod
    def _score_level(score) -> str:
        if score >= 80:
            return "good"
        if score >= 60:
            return "warn"
        return "bad"

    def _set_level_cell(self, table: QTableWidget, row: int, col: int, text: str, level: str):
        """Celda de texto coloreada con el nivel (good/warn/bad/info) del tema"""
        item = QTableWidgetItem()  # vacío: el texto lo pinta la etiqueta
        item.setData(Qt.UserRole, text)
        table.setItem(row, col, item)
        label = QLabel(text)
        label.setContentsMargins(6, 0, 6, 0)
        label.setStyleSheet("font-size: 11px; font-weight: 600;")
        self._set_level(label, "level", level)
        table.setCellWidget(row, col, label)
        # ResizeToContents no mide los cell widgets: ancho fijo según la etiqueta
        header = table.horizontalHeader()
        if header.sectionResizeMode(col) != QHeaderView.Stretch:
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            label.ensurePolished()
            width = max(label.sizeHint().width() + 24, header.sectionSizeHint(col))
            table.setColumnWidth(col, max(table.columnWidth(col), width))
    
    def _level_color(self, level: str) -> QColor:
        c = self.get_theme_colors()
        key = {"good": "success", "warn": "warning", "bad": "error", "info": "accent"}[level]
        return QColor(c[key])

    # === UI ===

    def _setup_ui(self):
        """Setup the user interface"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        # Header
        layout.addWidget(self._create_header())

        # Tab widget for different sections
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setIconSize(QSize(16, 16))
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setDrawBase(False)
        self.tab_widget = self.tabs  # BasePanel re-tiñe los iconos de self.tab_widget

        # Create all 17 tabs
        tabs = [
            (self._create_dashboard_tab, "Dashboard"),
            (self._create_meta_tab, "Meta Tags"),
            (self._create_heading_tab, "Headings"),
            (self._create_image_tab, tr("Imágenes")),
            (self._create_link_tab, tr("Enlaces")),
            (self._create_performance_tab, tr("Rendimiento")),
            (self._create_schema_tab, "Schema"),
            (self._create_accessibility_tab, tr("Accesibilidad")),
            (self._create_content_tab, tr("Contenido")),
            (self._create_mobile_tab, "Mobile"),
            (self._create_security_tab, tr("Seguridad")),
            (self._create_social_tab, "Redes Sociales"),
            (self._create_technical_tab, tr("Técnico")),
            (self._create_recommendations_tab, "Recomendaciones"),
            (self._create_history_tab, tr("Historial")),
            (self._create_export_tab, tr("Exportar")),
            (self._create_settings_tab, tr("Configuración")),
        ]
        for (create_method, title), icon_name in zip(tabs, self.TAB_ICONS):
            index = self.tabs.addTab(create_method(), title)
            self._register_tab_icon(index, icon_name)

        layout.addWidget(self.tabs)

        # Status bar
        self.status_label = QLabel(tr("Listo para analizar"))
        self.status_label.setObjectName("seoStatus")
        layout.addWidget(self.status_label)

    def _create_header(self):
        """Create header with title and analyze button"""
        header = QWidget()
        layout = QVBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Title row
        title_layout = QHBoxLayout()
        title_layout.setSpacing(8)
        title = QLabel(tr("SEO ANALYZER PRO"))
        title.setObjectName("seoTitle")
        title_layout.addWidget(title)

        tier_badge = QLabel(self.tier_manager.get_tier().upper())
        tier_badge.setObjectName("seoBadge")
        title_layout.addWidget(tier_badge)
        title_layout.addStretch()
        layout.addLayout(title_layout)

        # URL input and analyze button
        input_layout = QHBoxLayout()
        input_layout.setSpacing(6)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(tr("URL a analizar (vacío = página actual)"))
        self.url_input.returnPressed.connect(self.start_analysis)
        input_layout.addWidget(self.url_input, 1)

        self.analyze_btn = self.create_icon_button("zap", tr("Analizar"), self.start_analysis, size=30, icon_size=16)
        input_layout.addWidget(self.analyze_btn)

        layout.addLayout(input_layout)

        return header

    def _section_label(self, text: str) -> QLabel:
        """Separador de sección en el estilo de los paneles de Katphi"""
        label = QLabel(text.upper())
        label.setObjectName("seoSection")
        return label

    def _create_table(self, headers, object_name: str = "", stretch_col: int = 0) -> QTableWidget:
        """Tabla de solo lectura con el estilo del panel"""
        table = QTableWidget()
        if object_name:
            table.setObjectName(object_name)
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
        table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(26)
        table.setShowGrid(False)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setWordWrap(False)
        return table

    def _create_text_tab(self, title: str, placeholder: str) -> (QWidget, QTextEdit):
        """Pestaña con un título de sección y un texto de solo lectura"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(self._section_label(title))

        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlaceholderText(placeholder)
        layout.addWidget(text)
        return widget, text

    def _create_dashboard_tab(self):
        """Tab 1: Dashboard general"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)

        # Score cards
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(8)

        self.overall_score_label = QLabel("--")
        cards_layout.addWidget(self._create_card(tr("Puntuación"), self.overall_score_label))

        self.critical_label = QLabel("0")
        self.warnings_label = QLabel("0")
        self.info_label = QLabel("0")
        self._set_level(self.critical_label, "level", "bad")
        self._set_level(self.warnings_label, "level", "warn")
        self._set_level(self.info_label, "level", "info")
        cards_layout.addWidget(self._create_card(tr("Críticos"), self.critical_label))
        cards_layout.addWidget(self._create_card(tr("Advertencias"), self.warnings_label))
        cards_layout.addWidget(self._create_card("Info", self.info_label))

        layout.addLayout(cards_layout)

        # Analyzer scores table
        layout.addWidget(self._section_label(tr("Puntuación por análisis")))
        self.scores_table = self._create_table([tr("Análisis"), "Score", tr("Estado")])
        self.scores_table.setIconSize(QSize(14, 14))
        layout.addWidget(self.scores_table)

        return widget

    def _create_meta_tab(self):
        """Tab 2: Meta Tags Analysis"""
        return self._create_analyzer_tab("meta", "Meta Tags")

    def _create_heading_tab(self):
        """Tab 3: Headings Analysis"""
        return self._create_analyzer_tab("heading", "Headings")

    def _create_image_tab(self):
        """Tab 4: Images Analysis"""
        return self._create_analyzer_tab("image", tr("Imágenes"))

    def _create_link_tab(self):
        """Tab 5: Links Analysis"""
        return self._create_analyzer_tab("link", tr("Enlaces"))

    def _create_performance_tab(self):
        """Tab 6: Performance Analysis"""
        return self._create_analyzer_tab("performance", tr("Rendimiento"))

    def _create_schema_tab(self):
        """Tab 7: Schema Markup Analysis"""
        return self._create_analyzer_tab("schema", "Schema Markup")

    def _create_accessibility_tab(self):
        """Tab 8: Accessibility Analysis"""
        return self._create_analyzer_tab("accessibility", tr("Accesibilidad"))

    def _create_content_tab(self):
        """Tab 9: Content Analysis"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)
        
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(8)
        self.content_metric_labels = {}
        for key, caption in (("words", tr("Palabras")), ("chars", "Caracteres"),
                             ("paragraphs", tr("Párrafos")), ("avg", tr("Palabras/párrafo"))):
            value = QLabel("--")
            self.content_metric_labels[key] = value
            cards_layout.addWidget(self._create_card(caption, value))
        layout.addLayout(cards_layout)
        
        self.content_hint = QLabel(tr("Contenido óptimo: 1000-2500 palabras · párrafos cortos · listas y subtítulos"))
        self.content_hint.setObjectName("seoStatus")
        self.content_hint.setWordWrap(True)
        layout.addWidget(self.content_hint)

        # Keywords discovered in the page
        kw_header = QHBoxLayout()
        kw_header.addWidget(self._section_label(tr("Palabras clave descubiertas")))
        kw_header.addStretch()

        self.export_keywords_csv_btn = self.create_icon_button(
            "file-csv", tr("Exportar palabras clave a CSV"), lambda: self.export_keywords("csv"), size=28, icon_size=16
        )
        kw_header.addWidget(self.export_keywords_csv_btn)

        self.export_keywords_json_btn = self.create_icon_button(
            "file-json", tr("Exportar palabras clave a JSON"), lambda: self.export_keywords("json"), size=28, icon_size=16
        )
        kw_header.addWidget(self.export_keywords_json_btn)
        layout.addLayout(kw_header)

        self.keywords_table = self._create_table(
            [tr("Palabra clave"), tr("Tipo"), "Apariciones", tr("Densidad %"), tr("En title/H1/description")]
        )
        self.keywords_table.setSortingEnabled(True)
        layout.addWidget(self.keywords_table, 1)

        return widget

    def _create_mobile_tab(self):
        """Tab 10: Mobile Optimization"""
        widget, self.mobile_analysis = self._create_text_tab(
            tr("Optimización mobile"), tr("Análisis mobile aparecerá aquí...")
        )
        return widget

    def _create_security_tab(self):
        """Tab 11: Security"""
        widget, self.security_analysis = self._create_text_tab(
            tr("Seguridad"), tr("Análisis de seguridad aparecerá aquí...")
        )
        return widget

    def _create_social_tab(self):
        """Tab 12: Social Media"""
        widget, self.social_analysis = self._create_text_tab(
            "Redes sociales", tr("Análisis de redes sociales aparecerá aquí...")
        )
        return widget

    def _create_technical_tab(self):
        """Tab 13: Technical SEO"""
        widget, self.technical_analysis = self._create_text_tab(
            tr("SEO técnico"), tr("Análisis técnico aparecerá aquí...")
        )
        return widget

    def _create_recommendations_tab(self):
        """Tab 14: Recommendations"""
        widget, self.recommendations_list = self._create_text_tab(
            "Recomendaciones priorizadas", tr("Las recomendaciones aparecerán aquí después del análisis...")
        )
        return widget

    def _create_history_tab(self):
        """Tab 15: Analysis History"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(self._section_label(tr("Historial de análisis")))

        self.history_table = self._create_table([tr("Fecha"), "URL", "Score", "Acciones"], stretch_col=1)
        layout.addWidget(self.history_table)

        return widget

    def _create_export_tab(self):
        """Tab 16: Export Results"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(self._section_label(tr("Exportar resultados")))

        export_btns_layout = QHBoxLayout()
        export_btns_layout.setSpacing(6)

        # (formato, icono): informe completo en cada formato
        icons = {"pdf": "file-pdf", "docx": "file-text", "html": "code", "xlsx": "file-excel",
                 "md": "edit", "json": "file-json", "csv": "file-csv"}
        self.export_buttons = {}
        for fmt, (label, _filter) in REPORT_FORMATS.items():
            btn = self.create_icon_button(icons[fmt], tr("Exportar informe {label}", label=label),
                                          lambda checked=False, f=fmt: self.export_results(f))
            export_btns_layout.addWidget(btn)
            self.export_buttons[fmt] = btn
        self.export_json_btn = self.export_buttons["json"]
        self.export_csv_btn = self.export_buttons["csv"]
        self.export_pdf_btn = self.export_buttons["pdf"]
        export_btns_layout.addStretch()
        layout.addLayout(export_btns_layout)

        self.export_status = QLabel("")
        self.export_status.setObjectName("seoStatus")
        self.export_status.setWordWrap(True)
        layout.addWidget(self.export_status)

        layout.addStretch()
        return widget

    def _create_settings_tab(self):
        """Tab 17: Settings"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(self._section_label(tr("Suscripción")))

        layout.addWidget(QLabel(tr("Tier actual: {value}", value=self.tier_manager.get_tier().upper())))
        layout.addWidget(QLabel(tr("Analyzers disponibles: {count}", count=len(self.coordinator.get_available_analyzers()))))

        layout.addStretch()
        return widget

    def _create_analyzer_tab(self, analyzer_name: str, title: str):
        """Create a tab for a specific analyzer"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)

        # Title + score
        title_layout = QHBoxLayout()
        title_layout.addWidget(self._section_label(title))
        title_layout.addStretch()

        score_value = QLabel("--/100")
        score_value.setObjectName(f"{analyzer_name}_score")
        score_value.setStyleSheet("font-size: 18px; font-weight: 600;")
        title_layout.addWidget(score_value)
        layout.addLayout(title_layout)

        # Issues table
        issues_table = self._create_table([tr("Tipo"), tr("Mensaje"), tr("Elemento")], f"{analyzer_name}_table", stretch_col=1)
        layout.addWidget(issues_table, 1)

        # Recommendations
        layout.addWidget(self._section_label("Recomendaciones"))

        rec_text = QTextEdit()
        rec_text.setObjectName(f"{analyzer_name}_recommendations")
        rec_text.setReadOnly(True)
        rec_text.setMaximumHeight(100)
        layout.addWidget(rec_text)

        return widget

    def _create_card(self, title: str, value_label: QLabel):
        """Tarjeta compacta: valor grande + leyenda"""
        card = QFrame()
        card.setObjectName("seoCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)

        value_label.setObjectName("seoCardValue")
        layout.addWidget(value_label)

        caption = QLabel(title.upper())
        caption.setObjectName("seoCardCaption")
        layout.addWidget(caption)

        return card

    def _connect_signals(self):
        """Connect signals"""
        pass
    
    def start_analysis(self):
        """Start SEO analysis"""
        # Get URL
        url = self.url_input.text().strip()
        if not url and self.parent and hasattr(self.parent, 'tab_widget'):
            # Get current tab URL
            current_tab = self.parent.tab_widget.get_current_tab()
            if current_tab:
                url = current_tab.url().toString()
        
        if not url:
            self._set_status(tr("Por favor ingresa una URL"), "warn")
            return
        
        self.current_url = url
        self.url_input.setText(url)
        
        # Update status
        self._set_status(tr("Obteniendo HTML de {url}...", url=url), "busy")
        self.analyze_btn.setEnabled(False)
        
        # Get REAL HTML content from current tab
        if self.parent and hasattr(self.parent, 'tab_widget'):
            current_tab = self.parent.tab_widget.get_current_tab()
            if current_tab and hasattr(current_tab, 'page'):
                # Get HTML asynchronously
                current_tab.page().toHtml(self._on_html_received)
                return
        
        # Fallback: use requests to fetch HTML
        self._fetch_html_with_requests(url)
    
    def _on_html_received(self, html: str):
        """Callback when HTML is received from browser"""
        self.current_html = html
        self.status_label.setText(tr("Analizando {current_url}...", current_url=self.current_url))
        
        # Run analysis in thread
        self.worker = AnalysisWorker(self.coordinator, self.current_html, self.current_url)
        self.worker.finished.connect(self.on_analysis_finished)
        self.worker.error.connect(self.on_analysis_error)
        self.worker.start()
    
    def _fetch_html_with_requests(self, url: str):
        """Fetch HTML using requests as fallback"""
        try:
            import requests
            response = requests.get(url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            response.raise_for_status()
            self.current_html = response.text
            self.status_label.setText(tr("Analizando {url}...", url=url))
            
            # Run analysis
            self.worker = AnalysisWorker(self.coordinator, self.current_html, self.current_url)
            self.worker.finished.connect(self.on_analysis_finished)
            self.worker.error.connect(self.on_analysis_error)
            self.worker.start()
        except Exception as e:
            self.analyze_btn.setEnabled(True)
            self._set_status(f"Error obteniendo HTML: {str(e)}", "error")
            QMessageBox.critical(self, tr("Error"), tr("No se pudo obtener el HTML:\n{value}", value=str(e)))
    
    @Slot(dict)
    def on_analysis_finished(self, results: Dict[str, Any]):
        """Handle analysis completion"""
        self.current_results = results
        self.analyze_btn.setEnabled(True)
        self._render_results(results)
        
        score = results.get("overall", {}).get("score", 0)
        self._set_status(tr("Análisis completado - Score: {score}/100", score=score), "ok")
    
    def _render_results(self, results: Dict[str, Any]):
        """Pinta los resultados con los colores del tema activo"""
        # Update dashboard
        overall = results.get("overall", {})
        score = overall.get("score", 0)
        self.overall_score_label.setText(f"{score}")
        self._set_level(self.overall_score_label, "level", self._score_level(score))
        
        # Update issues summary
        summary = self.coordinator.get_summary()
        self.critical_label.setText(f"{summary.get('critical_issues', 0)}")
        self.warnings_label.setText(f"{summary.get('warnings', 0)}")
        self.info_label.setText(f"{summary.get('info', 0)}")
        
        # Update scores table
        self.scores_table.setRowCount(0)
        for analyzer_name, analyzer_results in results.items():
            if analyzer_name == "overall":
                continue
            
            row = self.scores_table.rowCount()
            self.scores_table.insertRow(row)
            
            info = self.coordinator.get_analyzer_info(analyzer_name)
            name_item = QTableWidgetItem(info.get('name', analyzer_name))
            icon_name = os.path.splitext(os.path.basename(info.get('icon', 'search.svg')))[0]
            name_item.setIcon(self._theme_icon(icon_name))
            self.scores_table.setItem(row, 0, name_item)
            self.scores_table.setItem(row, 1, QTableWidgetItem(f"{analyzer_results.get('score', 0)}/100"))
            
            severity = analyzer_results.get('severity', 'unknown')
            level = {"success": "good", "warning": "warn"}.get(severity, "bad")
            self._set_level_cell(self.scores_table, row, 2, severity.upper(), level)
        
        
        # Update analyzer tabs
        for analyzer_name, analyzer_results in results.items():
            if analyzer_name == "overall":
                continue
            self._update_analyzer_tab(analyzer_name, analyzer_results)
        
        # Update recommendations
        recommendations = self.coordinator.get_recommendations()
        if recommendations:
            rec_text = "\n\n".join([f"• {rec}" for rec in recommendations])
            self.recommendations_list.setPlainText(rec_text)
        
        # Update additional tabs with real data
        self._update_additional_tabs(results)
    
    def _update_analyzer_tab(self, analyzer_name: str, results: Dict[str, Any]):
        """Update a specific analyzer tab with results"""
        # Update score
        score_label = self.findChild(QLabel, f"{analyzer_name}_score")
        if score_label:
            score = results.get("score", 0)
            score_label.setText(f"{score}/100")
            self._set_level(score_label, "level", self._score_level(score))
        
        # Update issues table
        issues_table = self.findChild(QTableWidget, f"{analyzer_name}_table")
        if issues_table:
            issues_table.setRowCount(0)
            for issue in results.get("issues", []):
                row = issues_table.rowCount()
                issues_table.insertRow(row)
                
                level = {"error": "bad", "warning": "warn"}.get(issue.get("type"), "info")
                self._set_level_cell(issues_table, row, 0, issue.get("type", "").upper(), level)
                issues_table.setItem(row, 1, QTableWidgetItem(issue.get("message", "")))
                issues_table.setItem(row, 2, QTableWidgetItem(issue.get("element", "")))
            
        
        # Update recommendations
        rec_text = self.findChild(QTextEdit, f"{analyzer_name}_recommendations")
        if rec_text:
            recommendations = results.get("recommendations", [])
            if recommendations:
                rec_text.setPlainText("\n".join([f"• {rec}" for rec in recommendations]))
            else:
                rec_text.setPlainText(tr("No hay recomendaciones específicas."))
    
    @Slot(str)
    def on_analysis_error(self, error: str):
        """Handle analysis error"""
        self.analyze_btn.setEnabled(True)
        self._set_status(f"Error: {error}", "error")
        
        QMessageBox.critical(self, tr("Error de Análisis"), tr("Ocurrió un error durante el análisis:\n\n{error}", error=error))
    
    def build_current_report(self) -> Dict[str, Any]:
        """Informe del último análisis (estructura común a todos los formatos)."""
        names = {}
        for key in self.current_results:
            if key != "overall":
                try:
                    names[key] = self.coordinator.get_analyzer_info(key).get("name", key)
                except Exception:
                    pass
        return build_report(self.current_results, self.current_url, self.current_keywords, names)

    def save_report(self, format_type: str, filepath: str) -> str:
        """Guarda el informe sin diálogos (lo usa también el asistente del chat).
        Devuelve la ruta escrita; lanza una excepción si no se puede."""
        if not self.current_results:
            raise ValueError(tr("No hay resultados: ejecuta un análisis primero"))
        if not self.tier_manager.can_export_format(format_type):
            raise PermissionError(tr("El formato {value} no está disponible en tu plan", value=format_type.upper()))
        return write_report(self.build_current_report(), format_type, filepath, self.current_results)

    def export_results(self, format_type: str):
        """Exporta el informe al archivo que elija el usuario"""
        if not self.current_results:
            QMessageBox.warning(self, tr("Sin Resultados"), tr("No hay resultados para exportar. Ejecuta un análisis primero."))
            return

        if not self.tier_manager.can_export_format(format_type):
            QMessageBox.warning(
                self,
                tr("Formato No Disponible"),
                tr("El formato {value} no está disponible en tu tier actual.\n\nActualiza tu suscripción para desbloquear más formatos.", value=format_type.upper())
            )
            return

        label, file_filter = REPORT_FORMATS.get(format_type, (format_type.upper(), "Todos los archivos (*.*)"))
        start = os.path.join(os.path.expanduser("~"), default_filename(self.current_url, format_type))
        filename, _ = QFileDialog.getSaveFileName(self, tr("Guardar informe {label}", label=label), start, file_filter)
        if not filename:
            return

        try:
            path = self.save_report(format_type, filename)
            self._set_export_status(tr("Informe {label} guardado: {path}", label=label, path=path), "ok")
            QMessageBox.information(self, tr("Informe guardado"), tr("Informe {label} guardado en:\n{path}", label=label, path=path))
        except Exception as e:
            self._set_export_status(f"Error: {str(e)}", "error")
            QMessageBox.critical(self, tr("Error"), tr("No se pudo exportar el informe:\n{value}", value=str(e)))

    def _populate_keywords_table(self, keywords: list):
        """Fill the keywords table in the content tab"""
        self.keywords_table.setSortingEnabled(False)
        self.keywords_table.setRowCount(len(keywords))
        for row, kw in enumerate(keywords):
            count_item = QTableWidgetItem()
            count_item.setData(Qt.DisplayRole, kw["count"])
            density_item = QTableWidgetItem()
            density_item.setData(Qt.DisplayRole, kw["density"])
            self.keywords_table.setItem(row, 0, QTableWidgetItem(kw["keyword"]))
            self.keywords_table.setItem(row, 1, QTableWidgetItem(kw["type"]))
            self.keywords_table.setItem(row, 2, count_item)
            self.keywords_table.setItem(row, 3, density_item)
            self.keywords_table.setItem(row, 4, QTableWidgetItem(tr("Sí") if kw["in_key_tags"] else tr("No")))
        self.keywords_table.setSortingEnabled(True)

    def export_keywords(self, format_type: str):
        """Export the discovered keywords to CSV or JSON"""
        if not self.current_keywords:
            QMessageBox.warning(self, tr("Sin Palabras Clave"), tr("No hay palabras clave para exportar. Ejecuta un análisis primero."))
            return

        if not self.tier_manager.can_export_format(format_type):
            QMessageBox.warning(
                self,
                tr("Formato No Disponible"),
                tr("El formato {value} no está disponible en tu tier actual.\n\nActualiza tu suscripción para desbloquear más formatos.", value=format_type.upper())
            )
            return

        filters = {"json": "JSON Files (*.json)", "csv": "CSV Files (*.csv)"}
        safe_url = self.current_url.replace('://', '_').replace('/', '_')
        filename, _ = QFileDialog.getSaveFileName(
            self,
            tr("Guardar Palabras Clave"),
            f"keywords_{safe_url}.{format_type}",
            filters[format_type]
        )
        if not filename:
            return

        try:
            if format_type == "csv":
                import csv
                with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
                    writer = csv.writer(f)
                    writer.writerow(["keyword", "type", "count", "density_percent", "in_title_h1_description"])
                    for kw in self.current_keywords:
                        writer.writerow([kw["keyword"], kw["type"], kw["count"], kw["density"],
                                         "yes" if kw["in_key_tags"] else "no"])
            else:
                import json
                from datetime import datetime
                with open(filename, 'w', encoding='utf-8') as f:
                    json.dump({
                        "url": self.current_url,
                        "timestamp": datetime.now().isoformat(),
                        "keywords": self.current_keywords,
                    }, f, indent=2, ensure_ascii=False)
            QMessageBox.information(self, tr("Éxito"), tr("Palabras clave exportadas correctamente a:\n{filename}", filename=filename))
        except Exception as e:
            QMessageBox.critical(self, tr("Error"), tr("Error al exportar las palabras clave:\n{value}", value=str(e)))

    def _update_additional_tabs(self, results: Dict[str, Any]):
        """Update additional tabs with real analysis data"""
        from bs4 import BeautifulSoup
        
        try:
            soup = BeautifulSoup(self.current_html, 'html.parser')
            
            # Content Analysis
            text_content = soup.get_text()
            word_count = len(text_content.split())
            char_count = len(text_content)
            paragraphs = len(soup.find_all('p'))

            self.current_keywords = extract_keywords(self.current_html)
            self._populate_keywords_table(self.current_keywords)

            avg = word_count // paragraphs if paragraphs > 0 else 0
            for key, value in (("words", word_count), ("chars", char_count),
                               ("paragraphs", paragraphs), ("avg", avg)):
                self.content_metric_labels[key].setText(f"{value:,}".replace(",", "."))
            self._set_level(self.content_metric_labels["words"], "level",
                            "good" if 1000 <= word_count <= 2500 else "warn")
            
            # Mobile Analysis
            viewport = soup.find('meta', attrs={'name': 'viewport'})
            mobile_text = tr("OPTIMIZACIÓN MOBILE:\n\nViewport tag: {value}\n", value="Presente" if viewport else "Falta")
            if viewport:
                mobile_text += tr("Contenido: {value}\n", value=viewport.get('content', 'No especificado'))
            else:
                mobile_text += tr("\nAñade: <meta name='viewport' content='width=device-width, initial-scale=1'>\n")
            
            self.mobile_analysis.setPlainText(mobile_text)
            
            # Security Analysis
            security_text = tr("ANÁLISIS DE SEGURIDAD:\n\nProtocolo: {value}\n", value="HTTPS" if self.current_url.startswith('https') else "HTTP (inseguro)")
            if not self.current_url.startswith('https'):
                security_text += tr("\nRECOMENDACIÓN: Migra tu sitio a HTTPS para:\n")
                security_text += tr("  • Mejorar seguridad de usuarios\n")
                security_text += tr("  • Mejor posicionamiento en Google\n")
                security_text += tr("  • Aumentar confianza de visitantes\n")
            
            # Check for mixed content
            insecure_resources = []
            for tag in soup.find_all(['img', 'script', 'link']):
                src = tag.get('src') or tag.get('href', '')
                if src.startswith('http://'):
                    insecure_resources.append(src[:80])
            
            if insecure_resources:
                security_text += tr("\n{count} recursos HTTP en página HTTPS (mixed content)\n", count=len(insecure_resources))
            
            self.security_analysis.setPlainText(security_text)
            
            # Social Media Analysis
            og_tags = soup.find_all('meta', property=lambda x: x and x.startswith('og:'))
            twitter_tags = soup.find_all('meta', attrs={'name': lambda x: x and x.startswith('twitter:')})
            
            social_text = f"""REDES SOCIALES:

OPEN GRAPH TAGS:
{"Sí" if og_tags else "No"} Detectados: {len(og_tags)} tags

"""
            for tag in og_tags[:5]:  # Show first 5
                prop = tag.get('property', '')
                content = tag.get('content', '')[:50]
                social_text += f"  • {prop}: {content}\n"
            
            social_text += f"\nTWITTER CARDS:\n{"Sí" if twitter_tags else "No"} Detectados: {len(twitter_tags)} tags\n"
            
            if not og_tags:
                social_text += tr("\nAñade Open Graph tags para mejorar compartición en redes\n")
            
            self.social_analysis.setPlainText(social_text)
            
            # Technical SEO
            canonical = soup.find('link', rel='canonical')
            robots_meta = soup.find('meta', attrs={'name': 'robots'})
            
            canonical_status = "OK" if canonical else tr("FALTA")
            canonical_text = tr("Presente") if canonical else tr("Falta")
            robots_status = "OK" if robots_meta else "INFO"
            robots_text = tr("Presente") if robots_meta else tr("No especificado (por defecto: index, follow)")
            hreflang_status = "OK" if soup.find_all('link', rel='alternate', hreflang=True) else "INFO"
            
            technical_text = tr("SEO TÉCNICO:\n\nCANONICALS:\n{canonical_status} Canonical tag: {canonical_text}\n", canonical_status=canonical_status, canonical_text=canonical_text)
            if canonical:
                technical_text += f"  URL: {canonical.get('href', '')[:80]}\n"
            
            technical_text += f"""
ROBOTS META:
{robots_status} Robots tag: {robots_text}
"""
            if robots_meta:
                technical_text += tr("  Directivas: {value}\n", value=robots_meta.get('content', ''))
            
            # Check for hreflang
            hreflang_tags = soup.find_all('link', rel='alternate', hreflang=True)
            technical_text += f"""
HREFLANG:
{hreflang_status} Tags detectados: {len(hreflang_tags)}
"""
            
            self.technical_analysis.setPlainText(technical_text)
            
        except Exception as e:
            print(f"Error updating additional tabs: {e}")
    
    def cleanup(self):
        """Cleanup resources"""
        if hasattr(self, 'worker') and self.worker.isRunning():
            self.worker.quit()
            self.worker.wait()
