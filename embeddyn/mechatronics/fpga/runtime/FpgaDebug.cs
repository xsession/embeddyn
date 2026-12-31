// The way to the debugger of an FPGA design in the emulation: a server on this computer. One line asks, one line answers
// (debug.h). Only a run with the debugger includes this file:
//
//   include @FpgaDebug.cs; sysbus.fpga StartFpgaDebug 4711 true      true: the design waits for the debugger before its first clock
//
// When the last connection closes, the design goes on without stops.
using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Peripherals;

namespace Antmicro.Renode.Peripherals.SPI
{
    public static class FpgaDebug
    {
        public static void StartFpgaDebug(this IPeripheral fpga, int port, bool wait = false)
        {
            var method = fpga.GetType().GetMethod("DebugAsk", new[] { typeof(string) });
            if(method == null)
            {
                throw new RecoverableException("This peripheral has no FPGA debugger.");
            }
            var ask = (Func<string, string>)Delegate.CreateDelegate(typeof(Func<string, string>), fpga, method);
            var first = ask(wait ? "halt" : "status");
            if(first.Contains("\"error\""))
            {
                throw new RecoverableException(first);
            }
            var listener = new TcpListener(IPAddress.Loopback, port);
            listener.Start();
            var open = 0;
            new Thread(() =>
            {
                for(;;)
                {
                    var client = listener.AcceptTcpClient();
                    client.NoDelay = true;
                    Interlocked.Increment(ref open);
                    new Thread(() =>
                    {
                        try
                        {
                            using(client)
                            using(var reader = new StreamReader(client.GetStream(), new UTF8Encoding(false)))
                            {
                                for(var line = reader.ReadLine(); line != null; line = reader.ReadLine())
                                {
                                    var answer = Encoding.UTF8.GetBytes(ask(line) + "\n");
                                    client.GetStream().Write(answer, 0, answer.Length);
                                }
                            }
                        }
                        catch(IOException)
                        {
                        }
                        if(Interlocked.Decrement(ref open) == 0)
                        {
                            ask("detach");
                        }
                    }) { IsBackground = true, Name = "FPGA debugger" }.Start();
                }
            }) { IsBackground = true, Name = "FPGA debugger" }.Start();
        }
    }
}
