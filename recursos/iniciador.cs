// Iniciador do app (CarteiraDerivativos.exe): abre main.py com o pythonw, sem janela de console.
// Compilar: recursos\criar_executavel.bat
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("Carteira & Derivativos")]
[assembly: System.Reflection.AssemblyProduct("Carteira & Derivativos")]

static class Iniciador
{
    static string AcharPython(string pasta)
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string programas = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        string[] candidatos = {
            Path.Combine(local, @"Python\pythoncore-3.14-64\pythonw.exe"),
            Path.Combine(local, @"Programs\Python\Python314\pythonw.exe"),
            Path.Combine(programas, @"Python314\pythonw.exe"),
        };
        foreach (string c in candidatos)
            if (File.Exists(c)) return c;
        foreach (string p in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
        {
            try
            {
                string c = Path.Combine(p.Trim(), "pythonw.exe");
                if (File.Exists(c)) return c;
            }
            catch (ArgumentException) { }
        }
        return null;
    }

    [STAThread]
    static void Main()
    {
        string pasta = AppDomain.CurrentDomain.BaseDirectory;
        if (!File.Exists(Path.Combine(pasta, "main.py")))
        {
            MessageBox.Show("Não encontrei o main.py ao lado deste executável.\n" +
                "Deixe o CarteiraDerivativos.exe na pasta do projeto e use um atalho para ele.",
                "Carteira & Derivativos", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        string python = AcharPython(pasta);
        if (python == null)
        {
            MessageBox.Show("Não encontrei o Python 3.14. Rode o instalar_no_notebook.bat uma vez neste computador.",
                "Carteira & Derivativos", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        var info = new ProcessStartInfo(python, "main.py") { WorkingDirectory = pasta, UseShellExecute = false };
        try { Process.Start(info); }
        catch (Exception e)
        {
            MessageBox.Show("Não foi possível abrir o app:\n" + e.Message, "Carteira & Derivativos",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
