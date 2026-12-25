// What the image sensor of a camera sees: hands the pictures of a camera on a simulated mechanism (cameras.py) to the
// camera interface of the emulated chip. The firmware takes them as on the real board: over the DCMI and its DMA. Not hardware.
//
//   feed: Video.CameraFeed @ sysbus 0xF0D00000
//       dcmi: dcmi
//
// The Lab writes the value of the mechanism's pin <camera>_feed to offset 0: bits 31..20 the folder, 19..0 the picture. The
// bytes are in <temporary folder>/embeddyn-cameras-<user>/<folder>/<picture mod 8>.raw (or below $EMBEDDYN_CAMERAS).
// Reads: 0x00 the last value, 0x04 magic "CAMF", 0x08 pictures handed over, 0x0C pictures that could not be read.
using System;
using System.IO;

using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.Video
{
    public sealed class CameraFeed : IDoubleWordPeripheral, IKnownSize
    {
        public CameraFeed(IMachine machine, STM32H7_DCMI dcmi)
        {
            this.dcmi = dcmi;
            var given = Environment.GetEnvironmentVariable("EMBEDDYN_CAMERAS");
            folder = string.IsNullOrEmpty(given) ? Path.Combine(Path.GetTempPath(), "embeddyn-cameras-" + Environment.UserName) : given;
        }

        public long Size => 0x100;

        public void Reset()
        {
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x00: return last;
            case 0x04: return 0x464D4143;
            case 0x08: return taken;
            case 0x0C: return missed;
            }
            return 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset != 0 || value == last || value == 0)
            {
                return;
            }
            last = value;
            var path = Path.Combine(folder, (value >> 20).ToString("D4"), (value & 0xFFFFF) % 8 + ".raw");
            try
            {
                dcmi.LoadImage(path);
                taken++;
            }
            catch(Exception e) when(e is IOException || e is UnauthorizedAccessException)
            {
                missed++;
                this.Log(LogLevel.Warning, "no picture {0}: {1}", path, e.Message);
            }
        }

        private readonly STM32H7_DCMI dcmi;
        private readonly string folder;
        private uint last, taken, missed;
    }
}
