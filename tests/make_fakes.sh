#!/bin/bash
# Creates fake benchmark programs for the tests under $TEST_HOME and $TEST_HOME/fakebin.
S=$ZENBENCH_ROOT; H=$TEST_HOME; B=$H/fakebin
rm -rf $H; mkdir -p $B $H/.config/zenbench $H/Downloads/cinebench-r23 $H/Downloads/phoronix-test-suite $H/Downloads/Geekbench-7.1.0-Linux
echo "fake exe" > $H/Downloads/cinebench-r23/Cinebench.exe
cat > $B/wine <<EOT
#!/bin/bash
# fake wine running Cinebench R23: one "CB <score>" line per pass, plus wine noise
echo "0024:fixme:ntdll:NtQuerySystemInformation info_class SYSTEM_PERFORMANCE_INFORMATION"
echo "Cinebench R23.200 (RBBENCHMARK330542)"; echo "args: \$*"
for s in \$(cat $S/sim/cb_scores); do
  echo "Rendering (Pass)"; sleep 0.7
  if [ -f $S/sim/cb_mce ]; then
    N=\$(( \$(cut -d, -f2 $S/sim/kmsg | sort -n | tail -1) + 1 ))
    printf '3,%s,9,-;mce: [Hardware Error]: CPU 4: Machine Check: 0 Bank 5: be00000000800400\n' \$N >> $S/sim/kmsg
    rm $S/sim/cb_mce
  fi
  echo "CB \$s (0.00)"
done
echo "0110:err:d3d:wined3d_debug_callback 0x1234: \"Some vulkan noise 12345\"."
EOT
cat > $H/Downloads/phoronix-test-suite/phoronix-test-suite <<'EOT'
#!/bin/bash
sleep 2
echo -e "\e[1m7-Zip Compression 24.05:\e[0m\n    Test: Compression Rating:\n        61234\n\n    Average: 61112 MIPS"
echo -e "    Test: Decompression Rating:\n        52001\n\n    Average: 52010 MIPS"
read -p "    Would you like to save these test results (Y/n): " a
echo "ANSWER=[$a]"
EOT
cat > $H/Downloads/Geekbench-7.1.0-Linux/geekbench7 <<'EOT'
#!/bin/bash
for i in $(seq 1 60); do echo "Running test $i"; sleep 0.5; done; echo "Multi-Core Score  11234"
EOT
chmod +x $B/wine $H/Downloads/*/phoronix-test-suite $H/Downloads/*/geekbench7
printf '{"wine": "%s"}' "$B/wine" > $H/.config/zenbench/config.json
