import serial
import synnax as sy

PORT = "/dev/ttyACM0"
device = serial.Serial(PORT, 9600)

# Finds Synnax Desktop, unless sy login saved a Core.
client = sy.Synnax()

client.channels.create(
    name="arduino_command",
    data_type=sy.DataType.UINT8,
    virtual=True,
    retrieve_if_name_exists=True,
)

time = client.channels.create(
    name="arduino_time",
    is_index=True,
    data_type=sy.DataType.TIMESTAMP,
    retrieve_if_name_exists=True,
)

dtime = client.channels.create(
    name="device time",
    is_index=True,
    data_type=sy.DataType.TIMESTAMP,
    retrieve_if_name_exists=True,
)

#  pt values
client.channels.create(
    name="pt1",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="pt2",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="pt3",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="pt4",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)

#  load cell values
client.channels.create(
    name="lc1",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="lc2",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="lc3",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="lc4",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="lc5",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="lc6",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)

# motor statuses
client.channels.create(
    name="motor statuses",
    index=time.key,
    data_type=sy.DataType.UINT8,
    retrieve_if_name_exists=True,
)

client.channels.create(
    name="ethane vent",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="ethane run",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="nitrous vent",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="nitrous run",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)

client.channels.create(
    name="ethane mbv open limit",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="ethane mbv close limit",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="nitrous mbv open limit",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="nitrous mbv close limit",
    index=time.key,
    data_type=sy.DataType.BOOLEAN,
    retrieve_if_name_exists=True,
)

with client.open_streamer(["arduino_command"]) as streamer, client.open_writer(
    channels=[
        "device time", "arduino_time",
        "pt1", "pt2", "pt3", "pt4",
        "lc1", "lc2", "lc3", "lc4", "lc5", "lc6",
        "motor statuses",
        "ethane run", "ethane vent",
        "nitrous run", "nitrous vent",
        "ethane mbv open limit", "ethane mbv close limit",
        "nitrous mbv open limit", "nitrous mbv close limit",
    ]
) as writer:
    while True:
        frame = streamer.read(timeout=0)
        if frame is not None:
            command = int(frame["arduino_command"][-1])
            device.write(str(command).encode("utf-8"))

        line = device.readline().decode("utf-8").strip()
        try:
            time, pt1, pt2, pt3, pt4, lc1, lc2, lc3, lc4, lc5, lc6, ms = line.split(",")

            ev, er, nv, nr, embvo, embvc, nmbvo, nmbvc= list(ms)

            sample = {
                "arduino_time": int(time),

                "pt1": float(pt1),
                "pt2": float(pt2),
                "pt3": float(pt3),
                "pt4": float(pt4),

                "lc1": float(lc1),
                "lc2": float(lc2),
                "lc3": float(lc3),
                "lc4": float(lc4),
                "lc5": float(lc5),
                "lc6": float(lc6),

                "motor statuses": float(ms),
                "ethane run":bool(int(ev)),
                "ethane vent":bool(int(er)),
                "nitrous run":bool(int(nv)),
                "nitrous vent":bool(int(nr)),
                "ethane mbv open limit":bool(int(embvo)),
                "ethane mbv close limit":bool(int(embvc)),
                "nitrous mbv open limit":bool(int(nmbvo)),
                "nitrous mbv close limit":bool(int(nmbvc)),
            }
        except ValueError:
            continue
        writer.write({"device time": sy.TimeStamp.now(), **sample})
