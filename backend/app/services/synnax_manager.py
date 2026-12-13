"""
make a wrapper for synnax

it takes the

"""


import synnax as sy

import serial
import synnax as sy

PORT = "/dev/ttyACM0"

# Finds Synnax Desktop, unless sy login saved a Core.
client = sy.Synnax()

time = client.channels.create(
    name="arduino_time",
    is_index=True,
    data_type=sy.DataType.TIMESTAMP,
    retrieve_if_name_exists=True,
)
client.channels.create(
    name="arduino_value",
    index=time.key,
    data_type=sy.DataType.FLOAT32,
    retrieve_if_name_exists=True,
)

device = serial.Serial(PORT, 9600)
with client.open_writer(
    channels=["arduino_time", "arduino_value"],
) as writer:
    while True:
        line = device.readline().decode("utf-8").strip()
        try:
            value = float(line)
        except ValueError:
            continue
        writer.write({"arduino_time": sy.TimeStamp.now(), "arduino_value": value})
