DATA    ?= k3
CFG     ?= k3
NAME    ?= F
EPOCHS  ?= 3
RUNS    ?= 10
MIN3    ?= 4
BASEARGS ?=

.PHONY: l3-data l3-skew l3-base l3-node0-sim l3-node1 l3-node2 l3-node3 l3-run \
        l3-conditions l3-collect l3-counters

l3-data: $(FULL)
	$(VPY) host/fl_lab/make_data.py --iid --out data/k1
	$(VPY) host/fl_lab/make_data.py --alpha 1.0 --out data/k2
	$(VPY) host/fl_lab/make_data.py --alpha 0.3 --out data/k3
	$(VPY) host/fl_lab/make_data.py --alpha 0.1 --out data/k4
	@for i in 0 1 2 3; do cmp data/k3/data_$$i.bin data/data_$$i.bin || exit 1; done; echo "K3 збігається з даними ЛР1"
	@for k in k1 k2 k3 k4; do cmp data/$$k/test.bin data/test.bin || exit 1; done; echo "test.bin однаковий"

l3-skew: $(CORE)
	$(VPY) scripts/lab3_skew.py k1 k2 k3 k4

l3-base: $(CORE)
	$(VPY) scripts/lab3_baselines.py --data $(DATA) --out results/lab3/$(DATA) $(BASEARGS)

l3-node0-sim: $(FULL)
	$(SN) --port 9094 --node-config 'partition-id=0 backend="sim" data-path="$(CURDIR)/data/$(DATA)/data_0.bin"'

l3-node1: $(FULL)
	$(SN) --port 9095 --node-config 'partition-id=1 backend="sim" data-path="$(CURDIR)/data/$(DATA)/data_1.bin"'

l3-node2: $(FULL)
	$(SN) --port 9096 --node-config 'partition-id=2 backend="sim" data-path="$(CURDIR)/data/$(DATA)/data_2.bin"'

l3-node3: $(FULL)
	$(SN) --port 9097 --node-config 'partition-id=3 backend="sim" data-path="$(CURDIR)/data/$(DATA)/data_3.bin"'

l3-run: $(FULL)
	$(SN_BIN) flwr run host lab2 --stream --run-config "repo-root='$(CURDIR)' results-dir='results/lab3/$(CFG)/$(NAME)' num-rounds=$(RUNS) local-epochs=$(EPOCHS) min-nodes=$(MIN3) round-delay=0.0"

l3-conditions: $(CORE)
	$(VPY) scripts/lab3_conditions.py k1 k2 k3 k4

l3-collect: $(CORE)
	$(VPY) scripts/lab3_collect.py

l3-counters: $(CORE)
	cd host && PYTHONPATH=. $(VPY) -m fl_lab.board_stats read --port $(PORT)
