# Windows IPv4 listener ownership for the 127.0.0.1 health endpoint.
# The IP Helper API does not need a CIM provider or localized netstat output.
if (-not ('Kharazmi.TcpOwners' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace Kharazmi {
    public static class TcpOwners {
        [DllImport("iphlpapi.dll", ExactSpelling=true)]
        private static extern uint GetExtendedTcpTable(IntPtr table, ref int size,
            [MarshalAs(UnmanagedType.Bool)] bool sort, uint family, int tableClass, uint reserved);

        public static int[] ListeningOwners(int port) {
            const uint insufficientBuffer = 122;
            const uint ipv4 = 2;
            const int ownerPidListener = 3;
            const int rowSize = 24;
            int size = 0;
            uint error = GetExtendedTcpTable(IntPtr.Zero, ref size, false, ipv4, ownerPidListener, 0);
            if (error != insufficientBuffer) throw new Win32Exception((int)error);
            // The required size can change while other applications start/stop listeners.
            for (int attempt = 0; attempt < 3; ++attempt) {
                int capacity = size;
                IntPtr table = Marshal.AllocHGlobal(capacity);
                try {
                    error = GetExtendedTcpTable(table, ref size, false, ipv4, ownerPidListener, 0);
                    if (error == insufficientBuffer) continue;
                    if (error != 0) throw new Win32Exception((int)error);
                    if (capacity < 4) throw new InvalidOperationException("Invalid TCP table.");
                    int count = Marshal.ReadInt32(table);
                    if (count < 0 || count > (capacity - 4) / rowSize)
                        throw new InvalidOperationException("Invalid TCP table.");
                    var owners = new HashSet<int>();
                    for (int i = 0; i < count; ++i) {
                        int row = 4 + i * rowSize;
                        // MIB_TCPROW_OWNER_PID: address and port are in network byte order.
                        int address = Marshal.ReadInt32(table, row + 4);
                        int localPort = (Marshal.ReadByte(table, row + 8) << 8) | Marshal.ReadByte(table, row + 9);
                        if (localPort == port && (address == 0 || address == 0x0100007f))
                            owners.Add(Marshal.ReadInt32(table, row + 20));
                    }
                    var result = new int[owners.Count];
                    owners.CopyTo(result);
                    return result;
                } finally { Marshal.FreeHGlobal(table); }
            }
            throw new Win32Exception((int)insufficientBuffer);
        }
    }
}
'@
}
