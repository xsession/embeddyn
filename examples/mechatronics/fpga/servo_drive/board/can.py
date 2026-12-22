# For the monitor: prints what CAN0 sends, and give(id, 'hex bytes') hands it a frame as from the bus.
from Antmicro.Renode.Core.CAN import CANMessageFrame
import System
can0 = self.Machine['sysbus.can0']
def _heard(frame):
    print('CAN %x %s' % (frame.Id, ''.join('%02x' % b for b in frame.Data)))
can0.FrameSent += _heard
def give(identifier, data):
    values = [System.Byte(int(data[i:i + 2], 16)) for i in range(0, len(data), 2)]
    can0.OnFrameReceived(CANMessageFrame(System.UInt32(identifier), System.Array[System.Byte](values)))
