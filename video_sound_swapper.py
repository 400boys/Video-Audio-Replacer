import sys
import os
import re
import subprocess
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFileDialog, QLineEdit, QProgressBar, QMessageBox
)
from PyQt6.QtCore import QThread, pyqtSignal, QObject
from PyQt6.QtGui import QIcon

# --- Début du style de l'application (pour un look moderne) ---
STYLESHEET = """
QWidget {
    background-color: #2e2e2e;
    color: #e0e0e0;
    font-size: 14px;
}
QPushButton {
    background-color: #555;
    border: 1px solid #777;
    padding: 8px;
    min-width: 120px;
    border-radius: 5px;
}
QPushButton:hover {
    background-color: #666;
    border: 1px solid #888;
}
QPushButton:pressed {
    background-color: #444;
}
QPushButton:disabled {
    background-color: #404040;
    color: #888;
}
QLineEdit {
    background-color: #3e3e3e;
    border: 1px solid #555;
    padding: 5px;
    border-radius: 3px;
}
QLabel {
    padding: 5px;
}
QProgressBar {
    border: 1px solid #555;
    border-radius: 5px;
    text-align: center;
    color: white;
}
QProgressBar::chunk {
    background-color: #007acc;
    border-radius: 4px;
}
"""
# --- Fin du style ---

# Classe Worker pour effectuer la conversion en arrière-plan
class ConversionWorker(QObject):
    finished = pyqtSignal(str)
    error = pyqtSignal(str)
    progress = pyqtSignal(int)

    def __init__(self, video_path, audio_path, output_path):
        super().__init__()
        self.video_path = video_path
        self.audio_path = audio_path
        self.output_path = output_path
        self.is_running = True

    def run(self):
        try:
            # Importer ffmpeg ici pour qu'il soit dans le thread
            import ffmpeg

            # Obtenir la durée totale de la vidéo pour calculer la progression
            probe = ffmpeg.probe(self.video_path)
            duration_str = next((s['duration'] for s in probe['streams'] if s['codec_type'] == 'video'), None)
            if not duration_str:
                self.error.emit("Impossible de déterminer la durée de la vidéo source.")
                return
            total_duration = float(duration_str)

            # Définir les flux d'entrée
            input_video = ffmpeg.input(self.video_path)
            input_audio = ffmpeg.input(self.audio_path)

            # Construire la commande ffmpeg
            # vcodec='copy' est très rapide mais peut échouer si le conteneur ne supporte pas le codec.
            # 'libx264' est plus sûr.
            # 'shortest' garantit que la vidéo se termine avec le flux le plus court (vidéo ou audio).
            cmd = (
                ffmpeg
                .output(input_video['v'], input_audio['a'], self.output_path, vcodec='copy', acodec='aac', shortest=None)
                .overwrite_output()
                .compile()
            )

            # Exécuter la commande et capturer la sortie stderr pour la progression
            process = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, universal_newlines=True, encoding="utf-8")

            # Regex pour trouver le temps de progression dans la sortie de ffmpeg
            time_regex = re.compile(r"time=(\d{2}):(\d{2}):(\d{2})\.(\d{2})")

            for line in process.stderr:
                match = time_regex.search(line)
                if match:
                    hours = int(match.group(1))
                    minutes = int(match.group(2))
                    seconds = int(match.group(3))
                    current_time = hours * 3600 + minutes * 60 + seconds
                    progress_percent = int((current_time / total_duration) * 100)
                    self.progress.emit(progress_percent)

            process.wait()

            if process.returncode != 0:
                self.error.emit(f"FFmpeg a quitté avec une erreur (code {process.returncode}).")
            else:
                self.progress.emit(100)
                self.finished.emit(f"Conversion terminée avec succès !\nFichier sauvegardé : {self.output_path}")

        except ffmpeg.Error as e:
            self.error.emit(f"Erreur FFmpeg :\n{e.stderr.decode('utf8')}")
        except Exception as e:
            self.error.emit(f"Une erreur inattendue est survenue :\n{str(e)}")

# Fenêtre principale de l'application
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Remplacement Audio Vidéo")
        self.setMinimumSize(600, 400)
        self.setWindowIcon(QIcon.fromTheme("applications-multimedia"))

        self.video_path = ""
        self.audio_path = ""

        # Widget central et layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # Section pour la vidéo (visuel)
        main_layout.addWidget(self._create_file_input_group(
            "1. Sélectionnez la vidéo (qui gardera son image)",
            self.select_video_file
        ))
        self.video_line_edit = self.findChild(QLineEdit, "line_edit_1")

        # Section pour la vidéo (audio)
        main_layout.addWidget(self._create_file_input_group(
            "2. Sélectionnez la vidéo (qui donnera son son)",
            self.select_audio_file
        ))
        self.audio_line_edit = self.findChild(QLineEdit, "line_edit_2")

        main_layout.addStretch()

        # Barre de progression
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        # Label de statut
        self.status_label = QLabel("Prêt. Veuillez sélectionner deux fichiers.")
        main_layout.addWidget(self.status_label)

        # Bouton de conversion
        self.convert_button = QPushButton("Convertir")
        self.convert_button.setFixedHeight(40)
        self.convert_button.setEnabled(False)
        self.convert_button.clicked.connect(self.start_conversion)
        main_layout.addWidget(self.convert_button)

    def _create_file_input_group(self, label_text, callback):
        group_widget = QWidget()
        layout = QHBoxLayout(group_widget)
        layout.setContentsMargins(0,0,0,0)

        label = QLabel(label_text)

        # Utiliser un compteur pour nommer les objets de manière unique
        if not hasattr(self, "_line_edit_counter"):
            self._line_edit_counter = 1
        else:
            self._line_edit_counter += 1

        line_edit = QLineEdit()
        line_edit.setObjectName(f"line_edit_{self._line_edit_counter}")
        line_edit.setReadOnly(True)

        browse_button = QPushButton("Parcourir...")
        browse_button.clicked.connect(callback)

        v_layout = QVBoxLayout()
        v_layout.setContentsMargins(0,0,0,0)
        v_layout.addWidget(label)

        h_layout = QHBoxLayout()
        h_layout.setContentsMargins(0,0,0,0)
        h_layout.addWidget(line_edit)
        h_layout.addWidget(browse_button)

        v_layout.addLayout(h_layout)
        group_widget.setLayout(v_layout)

        return group_widget

    def select_video_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Sélectionner la vidéo principale", "", "Fichiers Vidéo (*.mp4 *.mkv *.avi *.mov *.flv);;Tous les fichiers (*)")
        if path:
            self.video_path = path
            self.video_line_edit.setText(os.path.basename(path))
            self.check_inputs()

    def select_audio_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Sélectionner la vidéo pour l'audio", "", "Fichiers Vidéo (*.mp4 *.mkv *.avi *.mov *.flv);;Tous les fichiers (*)")
        if path:
            self.audio_path = path
            self.audio_line_edit.setText(os.path.basename(path))
            self.check_inputs()

    def check_inputs(self):
        if self.video_path and self.audio_path:
            self.convert_button.setEnabled(True)
            self.status_label.setText("Prêt à convertir.")
        else:
            self.convert_button.setEnabled(False)

    def start_conversion(self):
        # Définir le chemin de sortie
        output_dir = os.path.dirname(self.video_path)
        base_name = os.path.splitext(os.path.basename(self.video_path))[0]
        output_path = os.path.join(output_dir, f"{base_name}_audio_remplace.mp4")

        # Proposer à l'utilisateur de choisir l'emplacement de sauvegarde
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Sauvegarder la vidéo modifiée",
            output_path,
            "Fichier MP4 (*.mp4);;Tous les fichiers (*)"
        )

        if not save_path:
            self.status_label.setText("Conversion annulée.")
            return

        self.set_ui_for_conversion(True)

        # Créer le worker et le thread
        self.thread = QThread()
        self.worker = ConversionWorker(self.video_path, self.audio_path, save_path)
        self.worker.moveToThread(self.thread)

        # Connecter les signaux
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.on_conversion_finished)
        self.worker.error.connect(self.on_conversion_error)
        self.worker.progress.connect(self.update_progress)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

    def set_ui_for_conversion(self, is_converting):
        self.convert_button.setEnabled(not is_converting)
        self.findChild(QPushButton, text="Parcourir...").setEnabled(not is_converting) # Simplifié, cible le premier
        self.progress_bar.setVisible(is_converting)
        if is_converting:
            self.status_label.setText("Conversion en cours... Veuillez patienter.")
            self.progress_bar.setValue(0)
        else:
            self.status_label.setText("Prêt.")

    def update_progress(self, value):
        self.progress_bar.setValue(value)

    def on_conversion_finished(self, message):
        self.set_ui_for_conversion(False)
        QMessageBox.information(self, "Succès", message)
        self.status_label.setText("Opération terminée.")

    def on_conversion_error(self, error_message):
        self.set_ui_for_conversion(False)
        QMessageBox.critical(self, "Erreur de Conversion", error_message)
        self.status_label.setText("Une erreur est survenue.")


if __name__ == '__main__':
    # Vérifier si ffmpeg est installé
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        app = QApplication(sys.argv) # Nécessaire pour afficher la QMessageBox
        QMessageBox.critical(None, "Erreur Critique",
                             "FFmpeg n'est pas trouvé.\n"
                             "Veuillez l'installer et vous assurer qu'il est dans le PATH de votre système.")
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
