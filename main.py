import yaml
from modules import discovery
import logging

def load_devices(path="devices.yaml"):
    with open(path) as f:
        return yaml.safe_load(f)["devices"]

def main():
    logging.basicConfig(level=logging.INFO)
    devices = load_devices()
    inv = discovery.discover(devices)
    print(inv)

if __name__ == "__main__":
    main()
