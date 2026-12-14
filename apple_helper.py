import tkinter as tk
from tkinter import messagebox
import threading, time, re, sys
import numpy as np
import mss
import pyautogui
import pytesseract
from PIL import Image, ImageOps, ImageEnhance, ImageTk, ImageDraw

def resource_path(relative):
    base = getattr(sys, "_MEIPASS", str(Path(__file__).resolve().parent))
    return str(Path(base) / relative)

from pathlib import Path
bundled_tesseract = resource_path(r"tesseract\\tesseract.exe")
if Path(bundled_tesseract).exists():
    pytesseract.pytesseract.tesseract_cmd = bundled_tesseract

ROWS, COLS = 10, 15
CELL_W = 42
pyautogui.FAILSAFE = True

def find_rectangles(board):
    """Return all axis-aligned rectangles whose cell values sum to 10."""
    r, c = board.shape
    out = []
    for top in range(r):
        sums = np.zeros(c, dtype=int)
        for bottom in range(top, r):
            sums += board[bottom]
            for left in range(c):
                total = 0
                for right in range(left, c):
                    total += sums[right]
                    if total == 10:
                        out.append((top, left, bottom, right, (bottom-top+1)*(right-left+1)))
                    elif total > 10:
                        break
    out.sort(key=lambda x: (-x[4], x[0], x[1]))
    return out

class AppleHelper:
    def __init__(self, root):
        self.root = root
        self.root.title("흑사과 헬퍼")
        self.root.geometry("540x690")
        self.root.resizable(False, False)
        self.first = None
        self.last = None
        self.board = None
        self.solutions = []
        self.current = 0
        self.overlay = None
        self.preview_img = None
        self.status = tk.StringVar(value="게임판 좌상단/우하단 사과 중앙을 먼저 지정하세요.")
        self._build()

    def _build(self):
        tk.Label(self.root, text="🍎 흑사과 헬퍼", font=("맑은 고딕", 20, "bold")).pack(pady=10)
        tk.Label(self.root, text="15열 × 10행 · 합계 10인 직사각형 탐색", font=("맑은 고딕", 10)).pack()
        frame = tk.Frame(self.root); frame.pack(pady=10)
        tk.Button(frame, text="① 좌상단 사과 중앙 지정", width=25, command=lambda:self.calibrate("first")).grid(row=0,column=0,padx=4,pady=4)
        tk.Button(frame, text="② 우하단 사과 중앙 지정", width=25, command=lambda:self.calibrate("last")).grid(row=1,column=0,padx=4,pady=4)
        self.cal_label = tk.Label(self.root, text="좌상단: 미설정   우하단: 미설정", fg="#555")
        self.cal_label.pack()
        tk.Button(self.root, text="③ 게임판 숫자 읽고 정답 찾기", width=34, height=2, bg="#ff9b35",
                  font=("맑은 고딕", 11, "bold"), command=self.analyze).pack(pady=12)
        nav = tk.Frame(self.root); nav.pack()
        tk.Button(nav, text="◀ 이전 정답", width=14, command=lambda:self.show_solution(-1)).grid(row=0,column=0,padx=4)
        tk.Button(nav, text="다음 정답 ▶", width=14, command=lambda:self.show_solution(1)).grid(row=0,column=1,padx=4)
        tk.Button(self.root, text="선택한 정답 자동 드래그 실행", width=34, height=2, bg="#b9e6bd",
                  font=("맑은 고딕", 11, "bold"), command=self.auto_click).pack(pady=10)
        tk.Button(self.root, text="표시 지우기", width=34, command=self.clear_overlay).pack()
        tk.Label(self.root, textvariable=self.status, wraplength=500, justify="left",
                 font=("맑은 고딕", 10), fg="#174b7a").pack(pady=12)
        self.preview = tk.Label(self.root, text="분석 결과 미리보기", bg="#222", fg="white", width=65, height=22)
        self.preview.pack(padx=8, pady=6)
        tk.Label(self.root, text="※ 자동 드래그 전 게임 화면을 활성화하세요. 마우스를 화면 왼쪽 위로 옮기면 즉시 중단됩니다.",
                 wraplength=510, fg="#a33", font=("맑은 고딕", 9)).pack(pady=5)

    def calibrate(self, which):
        self.root.iconify()
        self.status.set("3초 후 마우스 위치를 저장합니다. 지정할 사과의 정중앙에 포인터를 올려두세요.")
        def capture():
            time.sleep(3)
            pos = pyautogui.position()
            if which == "first": self.first = pos
            else: self.last = pos
            self.root.after(0, self._cal_done)
        threading.Thread(target=capture, daemon=True).start()

    def _cal_done(self):
        self.root.deiconify()
        a = "설정" if self.first else "미설정"
        b = "설정" if self.last else "미설정"
        self.cal_label.config(text=f"좌상단: {a}   우하단: {b}")
        self.status.set("좌표 저장 완료. 두 위치가 모두 설정되면 숫자를 분석하세요.")

    def cell_center(self, row, col):
        x0,y0 = self.first
        x1,y1 = self.last
        dx = (x1-x0)/(COLS-1)
        dy = (y1-y0)/(ROWS-1)
        return int(x0+col*dx), int(y0+row*dy)

    def read_digit(self, sct, x, y, dx, dy):
        # Crop the central portion of a cell, excluding neighboring apples.
        w = max(18, int(abs(dx)*0.62)); h = max(18, int(abs(dy)*0.62))
        box = {"left":int(x-w/2), "top":int(y-h/2), "width":w, "height":h}
        shot = sct.grab(box)
        im = Image.frombytes("RGB", shot.size, shot.rgb)
        gray = ImageOps.grayscale(im)
        gray = ImageEnhance.Contrast(gray).enhance(2.5)
        gray = gray.resize((gray.width*4, gray.height*4))
        # Tesseract accepts either dark or light digits; try both.
        for candidate in (gray, ImageOps.invert(gray)):
            txt = pytesseract.image_to_string(candidate, config="--psm 10 -c tessedit_char_whitelist=123456789").strip()
            m = re.search(r"[1-9]", txt)
            if m: return int(m.group(0))
        return 0

    def analyze(self):
        if not self.first or not self.last:
            messagebox.showwarning("좌표 설정 필요", "좌상단과 우하단 사과 중앙을 먼저 지정하세요.")
            return
        self.status.set("150개 사과 숫자를 읽는 중입니다...")
        self.root.update_idletasks()
        try:
            board = np.zeros((ROWS,COLS), dtype=int)
            x0,y0 = self.first; x1,y1 = self.last
            dx=(x1-x0)/(COLS-1); dy=(y1-y0)/(ROWS-1)
            with mss.mss() as sct:
                for r in range(ROWS):
                    for c in range(COLS):
                        x,y=self.cell_center(r,c)
                        board[r,c]=self.read_digit(sct,x,y,dx,dy)
            self.board=board
            missing=int(np.count_nonzero(board==0))
            self.solutions=find_rectangles(board)
            self.current=0
            self.status.set(f"분석 완료: 인식 실패 {missing}칸 / 정답 영역 {len(self.solutions)}개. 가장 많은 사과를 포함하는 영역부터 표시합니다.")
            self.show_solution(0)
            self.show_board_preview()
            if missing:
                messagebox.showwarning("숫자 인식 확인", f"{missing}개 칸을 읽지 못했습니다. 좌표를 사과 중앙에 정확히 맞춘 뒤 다시 분석하세요.")
        except Exception as e:
            messagebox.showerror("분석 오류", str(e))

    def show_board_preview(self):
        if self.board is None: return
        scale=27
        im=Image.new("RGB",(COLS*scale,ROWS*scale),(245,145,55))
        d=ImageDraw.Draw(im)
        for r in range(ROWS):
            for c in range(COLS):
                x=c*scale+scale//2; y=r*scale+scale//2
                d.ellipse((x-10,y-10,x+10,y+10),fill=(48,42,50))
                d.text((x-4,y-7),str(self.board[r,c] or "?"),fill="white")
        self.preview_img=ImageTk.PhotoImage(im)
        self.preview.config(image=self.preview_img,text="",width=0,height=0)

    def show_solution(self, direction):
        if not self.solutions:
            self.status.set("합계 10인 직사각형을 찾지 못했습니다.")
            self.clear_overlay()
            return
        self.current=(self.current+direction)%len(self.solutions)
        top,left,bottom,right,area=self.solutions[self.current]
        self.status.set(f"정답 {self.current+1}/{len(self.solutions)} · {area}개 사과 · 합계 10 · 행 {top+1}~{bottom+1}, 열 {left+1}~{right+1}")
        self.draw_overlay(top,left,bottom,right)

    def draw_overlay(self, top,left,bottom,right):
        self.clear_overlay()
        x0,y0=self.cell_center(top,left); x1,y1=self.cell_center(bottom,right)
        # Screen-space transparent overlay with click-through on Windows.
        ov=tk.Toplevel(self.root)
        ov.overrideredirect(True); ov.attributes("-topmost",True)
        sw,sh=pyautogui.size()
        ov.geometry(f"{sw}x{sh}+0+0")
        ov.configure(bg="magenta")
        try:
            ov.wm_attributes("-transparentcolor","magenta")
            import ctypes
            hwnd=ov.winfo_id()
            GWL_EXSTYLE=-20; WS_EX_LAYERED=0x80000; WS_EX_TRANSPARENT=0x20
            style=ctypes.windll.user32.GetWindowLongW(hwnd,GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(hwnd,GWL_EXSTYLE,style|WS_EX_LAYERED|WS_EX_TRANSPARENT)
        except Exception: pass
        canvas=tk.Canvas(ov,width=sw,height=sh,bg="magenta",highlightthickness=0)
        canvas.pack()
        sx=(self.last[0]-self.first[0])/(COLS-1)
        sy=(self.last[1]-self.first[1])/(ROWS-1)
        pad_x=abs(sx)*0.46; pad_y=abs(sy)*0.46
        canvas.create_rectangle(min(x0,x1)-pad_x,min(y0,y1)-pad_y,max(x0,x1)+pad_x,max(y0,y1)+pad_y,
                                outline="#00ff55",width=5)
        self.overlay=ov

    def clear_overlay(self):
        if self.overlay:
            try:self.overlay.destroy()
            except:pass
            self.overlay=None

    def auto_click(self):
        if not self.solutions:
            messagebox.showinfo("정답 없음","먼저 게임판을 분석하세요."); return
        top,left,bottom,right,area=self.solutions[self.current]
        if not messagebox.askyesno("자동 드래그 확인",
             f"합계 10인 영역을 드래그합니다.\n사과 {area}개 / 행 {top+1}~{bottom+1}, 열 {left+1}~{right+1}\n게임 화면을 앞으로 가져온 뒤 확인을 누르세요."):
            return
        self.root.iconify()
        self.clear_overlay()
        time.sleep(0.8)
        start=self.cell_center(top,left); end=self.cell_center(bottom,right)
        try:
            pyautogui.moveTo(*start,duration=0.15)
            pyautogui.dragTo(*end,duration=0.45,button="left")
        except Exception as e:
            messagebox.showerror("클릭 오류",str(e))
        self.root.deiconify()
        self.status.set("드래그 실행 완료. 게임판이 바뀌었으면 다시 분석 버튼을 누르세요.")

def main():
    root=tk.Tk()
    app=AppleHelper(root)
    root.mainloop()

if __name__=="__main__":
    main()
