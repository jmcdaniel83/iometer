// Prints the wire layout of Dynamo's protocol structs as JSON.
// Compile it with the same flags as the Dynamo build you want to talk to,
// so the Python bridge matches that build exactly (Linux vs Windows differ).
#include "IOMessage.h"
#include <cstdio>
#include <cstddef>

static bool first;
#define BEGIN(T) printf("%s\n  \"%s\": {\"_size\": %zu", first ? "" : ",", #T, sizeof(T)); first = false
#define F(T, f) printf(", \"%s\": %zu", #f, offsetof(T, f))
#define END() printf("}")
#define C(name) printf(",\n  \"%s\": %lld", #name, (long long)(name))
// Target type codes are enums with the top bit set. MSVC treats them as signed
// int (negative), GCC as unsigned; always print them as unsigned 32-bit values.
#define CT(name) printf(",\n  \"%s\": %llu", #name, (unsigned long long)(unsigned int)(name))

int main() {
	printf("{\"structs\": {");
	first = true;
	BEGIN(Message); F(Message, purpose); F(Message, data); END();
	BEGIN(Data_Message); F(Data_Message, size); F(Data_Message, count); F(Data_Message, data); END();
	BEGIN(Manager_Info); F(Manager_Info, version); F(Manager_Info, names); F(Manager_Info, port_number);
		F(Manager_Info, processors); F(Manager_Info, timer_resolution); END();
	BEGIN(Disk_Spec); F(Disk_Spec, has_partitions); F(Disk_Spec, not_mounted); F(Disk_Spec, ready);
		F(Disk_Spec, sector_size); F(Disk_Spec, maximum_size); F(Disk_Spec, starting_sector); END();
	BEGIN(Target_Spec); F(Target_Spec, name); F(Target_Spec, actual_name); F(Target_Spec, basic_name);
		F(Target_Spec, read_only); F(Target_Spec, test_connection_rate); F(Target_Spec, type);
		F(Target_Spec, disk_info); F(Target_Spec, queue_depth); F(Target_Spec, DataPattern);
		F(Target_Spec, trans_per_conn); F(Target_Spec, random); F(Target_Spec, use_fixed_seed);
		F(Target_Spec, fixed_seed_value); END();
	BEGIN(Access_Spec); F(Access_Spec, of_size); F(Access_Spec, reads); F(Access_Spec, random);
		F(Access_Spec, delay); F(Access_Spec, burst); F(Access_Spec, align); F(Access_Spec, reply);
		F(Access_Spec, size); END();
	BEGIN(Test_Spec); F(Test_Spec, name); F(Test_Spec, default_assignment); F(Test_Spec, access); END();
	BEGIN(Raw_Result); F(Raw_Result, bytes_read); F(Raw_Result, bytes_written); F(Raw_Result, read_count);
		F(Raw_Result, write_count); F(Raw_Result, read_errors); F(Raw_Result, write_errors);
		F(Raw_Result, max_raw_read_latency); F(Raw_Result, read_latency_sum);
		F(Raw_Result, max_raw_write_latency); F(Raw_Result, write_latency_sum);
		F(Raw_Result, counter_time); F(Raw_Result, latency_bin); END();
	BEGIN(Target_Results); F(Target_Results, count); F(Target_Results, result); END();
	BEGIN(Worker_Results); F(Worker_Results, time); F(Worker_Results, target_results); END();
	BEGIN(CPU_Results); F(CPU_Results, count); F(CPU_Results, CPU_utilization); END();
	BEGIN(Manager_Results); F(Manager_Results, time_counter); F(Manager_Results, cpu_results); END();
	printf("\n},\n\"constants\": {\n  \"_\": 0");
	C(LOGIN); C(ADD_WORKERS); C(REPORT_TARGETS); C(START); C(BEGIN_IO); C(RECORD_OFF); C(STOP);
	C(REPORT_RESULTS); C(REPORT_UPDATE); C(STOP_PREPARE); C(SET_TARGETS); C(SET_ACCESS);
	C(LOGIN_OK); C(WRONG_VERSION); C(PREP_DISKS); C(READY); C(RECORD_ON); C(RESET); C(EXIT);
	C(MANAGER); C(ALL_WORKERS); C(IOERROR); C(MAX_TARGETS); C(MAX_ACCESS_SPECS); C(MAX_CPUS);
	C(CPU_RESULTS); C(LATENCY_BIN_SIZE); C(FIRST_SNAPSHOT); C(LAST_SNAPSHOT); C(MAX_NAME);
	C(MAX_NETWORK_NAME); C(MAX_WORKER_NAME); C(MAX_VERSION_LENGTH); C(CPU_TOTAL_UTILIZATION);
	CT(GenericDiskType); CT(PhysicalDiskType); CT(LogicalDiskType);
	C(DATA_PATTERN_REPEATING_BYTES); C(DATA_PATTERN_PSEUDO_RANDOM); C(DATA_PATTERN_FULL_RANDOM);
	printf("\n}}\n");
	return 0;
}
