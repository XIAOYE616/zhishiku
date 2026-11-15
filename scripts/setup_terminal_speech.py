"""Download the official SenseVoiceSmall model to D:; no speaker model."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.terminal_speech import ROOT, model_path
from modelscope import snapshot_download
if __name__ == '__main__':
    snapshot_download('iic/SenseVoiceSmall', local_dir=str(model_path()))
    print('SenseVoiceSmall downloaded:', model_path())
