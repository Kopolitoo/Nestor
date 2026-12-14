// Lanceur Nestor.exe : démarre Nestor (.venv\Scripts\pythonw.exe -m nestor) depuis son dossier.
// Il sert à ce que Windows affiche « Nestor » (et son icône) au lieu de « pythonw » ou
// « Program » : menu Démarrer, applications au démarrage, bureau. Compilé par compiler.ps1
// (fabriquer.ps1 de l'installateur), avec le compilateur C# fourni avec Windows (.NET 4).
//   Nestor.exe            -> démarre le service, sans fenêtre (démarrage avec Windows)
//   Nestor.exe --ouvrir   -> le démarre s'il ne tourne pas, puis ouvre sa page dans le navigateur
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Nestor")]
[assembly: AssemblyProduct("Nestor")]
[assembly: AssemblyDescription("Assistant local : maison, notes, tâches et agenda")]

static class Lanceur
{
    [STAThread]
    static int Main(string[] args)
    {
        string dossier = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(dossier, @".venv\Scripts\pythonw.exe");
        if (!File.Exists(python))
        {
            MessageBox.Show(
                "Python est introuvable dans le dossier de Nestor :\n" + python +
                "\n\nPour réparer : menu Démarrer > Nestor - outils > Réparer l'installation de Nestor.",
                "Nestor", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        // Les paramètres reçus (--ouvrir, --console…) sont passés à Nestor.
        string suite = "";
        foreach (string a in args)
            suite += " \"" + a.Replace("\"", "\\\"") + "\"";
        var demarrage = new ProcessStartInfo(python, "-m nestor" + suite)
        {
            WorkingDirectory = dossier,
            UseShellExecute = false,
        };
        Process.Start(demarrage);
        return 0;
    }
}
