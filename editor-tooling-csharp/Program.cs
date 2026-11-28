using System;
using System.IO;
using System.IO.Compression;
using System.Text.Json;

namespace VectorPitchEditor;

// Frostbite-style Superbundle (.toc + .cas) & FCIQ Roster Tooling for ASUS TUF F15 (Windows x64)
public record SuperbundleEntry(string AssetPath, long Offset, int CompressedBytes, int RawBytes);

public static class Program
{
    public static void Main(string[] args)
    {
        Console.WriteLine("VectorPitch 2027 C# Editor & Superbundle Tool (.NET 8 / x64)");
        Console.WriteLine("Target Hardware Profile: GTX 1650 Ti / 16GB RAM / 144Hz Display (FSR 3 Ready)");
        if (args.Length >= 2 && args[0] == "inspect-toc" && File.Exists(args[1]))
        {
            var json = File.ReadAllText(args[1]);
            Console.WriteLine($"Loaded Superbundle TOC ({args[1]}): {json.Length} bytes");
        }
        else
        {
            Console.WriteLine("Usage: dotnet run -- inspect-toc ../build-automation/dist/vectorpitch_core.toc");
        }
    }
}
