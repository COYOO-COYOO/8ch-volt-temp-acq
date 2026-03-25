import csv
import os
import queue
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import serial
from serial.tools import list_ports


class SerialReceiverApp:
    VOLTAGE_COUNT = 8
    TEMP_COUNT = 8
    TOTAL_COUNT = VOLTAGE_COUNT + TEMP_COUNT

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Serial Receiver - Voltage Capture")
        self.root.geometry("900x600")

        self.ser = None
        self.read_thread = None
        self.stop_event = threading.Event()
        self.data_queue: queue.Queue[tuple[str, str]] = queue.Queue()

        self.csv_path = ""
        self.csv_file = None
        self.csv_writer = None
        self.csv_header_written = False
        self.csv_value_count = 0
        self.save_dir = os.path.abspath(os.path.dirname(__file__))

        self._build_ui()
        self._refresh_ports()
        self._poll_queue()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Port:").pack(side="left")
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(
            top, textvariable=self.port_var, width=18, state="readonly"
        )
        self.port_combo.pack(side="left", padx=6)

        ttk.Button(top, text="Refresh", command=self._refresh_ports).pack(side="left")

        ttk.Label(top, text="Baud: 115200").pack(side="left", padx=12)

        self.start_btn = ttk.Button(top, text="Start", command=self._start)
        self.start_btn.pack(side="left", padx=6)

        self.stop_btn = ttk.Button(top, text="Stop", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left")

        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(self.root, textvariable=self.status_var, padding=(10, 0)).pack(
            fill="x"
        )

        self.file_var = tk.StringVar(value="CSV: Not started")
        ttk.Label(self.root, textvariable=self.file_var, padding=(10, 0)).pack(
            fill="x"
        )

        path_frame = ttk.Frame(self.root, padding=(10, 0))
        path_frame.pack(fill="x")
        ttk.Label(path_frame, text="CSV Folder:").pack(side="left")
        self.path_var = tk.StringVar(value=self.save_dir)
        self.path_entry = ttk.Entry(
            path_frame, textvariable=self.path_var, state="readonly"
        )
        self.path_entry.pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(path_frame, text="Browse", command=self._choose_folder).pack(
            side="left"
        )

        text_frame = ttk.Frame(self.root, padding=10)
        text_frame.pack(fill="both", expand=True)

        self.text = tk.Text(text_frame, wrap="none")
        self.text.pack(side="left", fill="both", expand=True)

        y_scroll = ttk.Scrollbar(text_frame, orient="vertical", command=self.text.yview)
        y_scroll.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=y_scroll.set)

    def _refresh_ports(self) -> None:
        ports = [p.device for p in list_ports.comports()]
        self.port_combo["values"] = ports
        if ports and self.port_var.get() not in ports:
            self.port_var.set(ports[0])
        if not ports:
            self.port_var.set("")

    def _start(self) -> None:
        port = self.port_var.get()
        if not port:
            messagebox.showerror("Error", "No serial port detected")
            return

        try:
            self.ser = serial.Serial(port, 115200, timeout=0.2)
        except Exception as exc:
            messagebox.showerror("Open port failed", str(exc))
            return

        self.stop_event.clear()
        self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.read_thread.start()

        self._open_csv()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.status_var.set(f"Receiving: {port} @ 115200")

    def _stop(self) -> None:
        self.stop_event.set()
        if self.read_thread and self.read_thread.is_alive():
            self.read_thread.join(timeout=1.0)
        self.read_thread = None

        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None

        self._close_csv()
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.status_var.set("Stopped")

    def _read_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                line = self.ser.readline()
            except Exception:
                break

            if not line:
                continue

            text = line.decode(errors="ignore").strip()
            if not text:
                continue

            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            self.data_queue.put((ts, text))

    def _poll_queue(self) -> None:
        while True:
            try:
                ts, text = self.data_queue.get_nowait()
            except queue.Empty:
                break
            display_text = text.replace(",", "  ")
            line = f"{ts}  {display_text}\n"
            self.text.insert("end", line)
            self.text.see("end")
            self._write_csv(ts, text)

        self.root.after(50, self._poll_queue)

    def _open_csv(self) -> None:
        folder = self.save_dir
        if not folder or not os.path.isdir(folder):
            if self.save_dir:
                messagebox.showerror(
                    "Error", "CSV folder not found, using script folder."
                )
            folder = os.path.abspath(os.path.dirname(__file__))
            self.save_dir = folder
            self.path_var.set(folder)
        filename = datetime.now().strftime("serial_%Y%m%d_%H%M%S.csv")
        self.csv_path = os.path.join(folder, filename)
        self.csv_file = open(self.csv_path, "w", newline="", encoding="utf-8")
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_header_written = False
        self.csv_value_count = 0
        self.file_var.set(f"CSV: {self.csv_path}")

    def _write_csv(self, ts: str, text: str) -> None:
        if not self.csv_writer:
            return

        values = self._extract_values(text)
        if not values:
            return

        if not self.csv_header_written:
            self.csv_value_count = self.TOTAL_COUNT
            header = ["timestamp"]
            header += [f"v{i + 1}" for i in range(self.VOLTAGE_COUNT)]
            header += [f"t{i + 1}" for i in range(self.TEMP_COUNT)]
            self.csv_writer.writerow(header)
            self.csv_header_written = True

        row_vals = values[: self.csv_value_count]
        if len(row_vals) < self.csv_value_count:
            row_vals.extend([""] * (self.csv_value_count - len(row_vals)))
        self.csv_writer.writerow([ts] + row_vals)

    @staticmethod
    def _extract_values(text: str) -> list[str]:
        if ":" in text:
            text = text.split(":", 1)[1]
        text = text.replace(",", " ")
        values: list[str] = []
        for part in text.split():
            try:
                float(part)
            except ValueError:
                continue
            values.append(part)
        return values

    def _close_csv(self) -> None:
        if self.csv_file:
            try:
                self.csv_file.flush()
                self.csv_file.close()
            except Exception:
                pass
        self.csv_file = None
        self.csv_writer = None
        self.csv_header_written = False
        self.csv_value_count = 0

    def _choose_folder(self) -> None:
        selected = filedialog.askdirectory(
            initialdir=self.save_dir or os.path.abspath(os.path.dirname(__file__))
        )
        if selected:
            self.save_dir = selected
            self.path_var.set(selected)

    def _on_close(self) -> None:
        self._stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    SerialReceiverApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
