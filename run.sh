#!/bin/bash
#copy .env file to config.env
cp .env config.env
set -a
source config.env
set +a
#start bot with nohup command
source venv/bin/activate
nohup python3 -u run.py &>> bot.log &