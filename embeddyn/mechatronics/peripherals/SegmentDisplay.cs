// Seven-segment digits as a picture. Either wired to pins (one digit, or several that the firmware scans one after the
// other), or the glass of a driver chip whose model says which segments it lights (TM1637).
//
//   digits: Video.SegmentDisplay @ sysbus
//       digits: 4
//       segmentsActiveLow: true       // common anode: low lights a segment
//       digitsActiveLow: true
//   gpioPortB:
//       [0-7] -> digits@[0-7]         // segments A to G and the point
//       [8-11] -> digits@[8-11]       // digits 1 to 4, left to right
//
//   glass: Video.SegmentDisplay @ sysbus
//       digits: 4
//       driver: disp                  // its Segments property: "3F 06 5B 4F", bit 0 is segment A
//
// A scanned segment is as bright as the share of time it was lit since the last look, as the eye sees it.
using System;
using System.Globalization;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;

namespace Antmicro.Renode.Peripherals.Video
{
    public sealed class SegmentDisplay : IGPIOReceiver, IDisplayFrameSource
    {
        public SegmentDisplay(IMachine machine, int digits = 1, bool segmentsActiveLow = false, bool digitsActiveLow = false, IPeripheral driver = null)
        {
            if(digits < 1 || digits > 16)
            {
                throw new ConstructionException("digits must be between 1 and 16");
            }
            this.machine = machine;
            this.digits = digits;
            this.segmentsActiveLow = segmentsActiveLow;
            this.digitsActiveLow = digitsActiveLow;
            this.driver = driver;
            if(driver != null)
            {
                segments = driver.GetType().GetProperty("Segments")
                    ?? throw new ConstructionException("the driver's model has no Segments property");
            }
            lit = new ulong[digits, 8];
            Reset();
        }

        public void Reset()
        {
            lock(sync)
            {
                for(var k = 0; k < 8; k++)
                {
                    segment[k] = segmentsActiveLow;
                }
                for(var k = 0; k < digit.Length; k++)
                {
                    digit[k] = digitsActiveLow;
                }
                Array.Clear(lit, 0, lit.Length);
                since = last = Now;
            }
        }

        public void OnGPIO(int number, bool value)
        {
            lock(sync)
            {
                Settle();
                if(number >= 0 && number < 8)
                {
                    segment[number] = value;
                }
                else if(number >= 8 && number < 8 + digits)
                {
                    digit[number - 8] = value;
                    scanned = true;
                }
            }
        }

        public int FrameWidth => digits * CellWidth;

        public int FrameHeight => CellHeight;

        public bool FrameIsGrey => true;

        public byte[] RenderFrame()
        {
            var level = new double[digits, 8];
            lock(sync)
            {
                if(driver != null)
                {
                    var codes = ((string)segments.GetValue(driver, null) ?? "").Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
                    for(var d = 0; d < Math.Min(digits, codes.Length); d++)
                    {
                        var code = int.Parse(codes[d], NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                        for(var k = 0; k < 8; k++)
                        {
                            level[d, k] = (code >> k) & 1;
                        }
                    }
                }
                else
                {
                    Settle();
                    var span = (double)(last - since);
                    for(var d = 0; d < digits; d++)
                    {
                        for(var k = 0; k < 8; k++)
                        {
                            var share = span > 0 ? lit[d, k] / span : On(d, k) ? 1 : 0;
                            level[d, k] = Math.Min(1, share * digits);       // scanned digits are driven harder
                        }
                    }
                    Array.Clear(lit, 0, lit.Length);
                    since = last;
                }
            }
            var frame = new byte[FrameWidth * FrameHeight];
            for(var d = 0; d < digits; d++)
            {
                for(var k = 0; k < 8; k++)
                {
                    // dark segments show faintly, as they do behind the glass
                    Draw(frame, d, k, (byte)(22 + 233 * Math.Sqrt(Math.Round(level[d, k], 2))));
                }
            }
            return frame;
        }

        private void Draw(byte[] frame, int d, int k, byte value)
        {
            var box = Boxes[k];
            for(var y = box[1]; y < box[3]; y++)
            {
                for(var x = box[0]; x < box[2]; x++)
                {
                    // pointed ends
                    var along = k == 0 || k == 3 || k == 6 ? Math.Min(x - box[0], box[2] - 1 - x) : Math.Min(y - box[1], box[3] - 1 - y);
                    var across = k == 0 || k == 3 || k == 6 ? Math.Abs(2 * y - box[1] - box[3] + 1) / 2 : Math.Abs(2 * x - box[0] - box[2] + 1) / 2;
                    if(k == 7 || along >= across)
                    {
                        frame[y * FrameWidth + d * CellWidth + x] = value;
                    }
                }
            }
        }

        private bool On(int d, int k) => segment[k] != segmentsActiveLow && (!scanned || digit[d] != digitsActiveLow);

        private void Settle()
        {
            var now = Now;
            if(now > last)
            {
                for(var d = 0; d < digits; d++)
                {
                    for(var k = 0; k < 8; k++)
                    {
                        if(On(d, k))
                        {
                            lit[d, k] += now - last;
                        }
                    }
                }
                last = now;
            }
        }

        private ulong Now => machine.ClockSource.CurrentValue.Ticks;

        private bool scanned;
        private ulong since;
        private ulong last;
        private readonly ulong[,] lit;
        private readonly bool[] segment = new bool[8];
        private readonly bool[] digit = new bool[16];
        private readonly int digits;
        private readonly bool segmentsActiveLow;
        private readonly bool digitsActiveLow;
        private readonly IPeripheral driver;
        private readonly System.Reflection.PropertyInfo segments;
        private readonly IMachine machine;
        private readonly object sync = new object();

        private const int CellWidth = 36;
        private const int CellHeight = 56;

        // A (top), B, C, D (bottom), E, F, G (middle), point: left, top, right, bottom
        private static readonly int[][] Boxes =
        {
            new[] { 7, 4, 26, 9 }, new[] { 24, 6, 29, 28 }, new[] { 24, 28, 29, 50 }, new[] { 7, 47, 26, 52 },
            new[] { 4, 28, 9, 50 }, new[] { 4, 6, 9, 28 }, new[] { 7, 25, 26, 30 }, new[] { 31, 47, 35, 52 },
        };
    }
}
