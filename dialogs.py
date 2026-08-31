from ttkbootstrap.dialogs import Messagebox


def askyesno(title: str, message: str) -> bool:
    resposta = Messagebox.yesno(message, title)
    return resposta == "Yes"


def showinfo(title: str, message: str):
    Messagebox.show_info(message, title)


def showwarning(title: str, message: str):
    Messagebox.show_warning(message, title)


def showerror(title: str, message: str):
    Messagebox.show_error(message, title)