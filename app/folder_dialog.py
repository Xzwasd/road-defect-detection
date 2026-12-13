"""Native Windows folder picker invoked locally by the Streamlit process."""
import sys
from tkinter import Tk, filedialog


if __name__ == "__main__":
    window = Tk()
    window.withdraw()
    window.attributes("-topmost", True)
    try:
        folder = filedialog.askdirectory(parent=window, title="RoadVision — выбрать папку",
                                         mustexist=True)
        if folder:
            sys.stdout.buffer.write(folder.encode("utf-8"))
    finally:
        window.destroy()
