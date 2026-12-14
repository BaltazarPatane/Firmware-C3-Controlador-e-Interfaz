#include "wifi_record.hpp"
#include <iostream>
#include <string>
int main() {
  bridge::WifiRecord record{};
  if(!std::cin.read(reinterpret_cast<char *>(&record), sizeof(record))) return 2;
  if(!record.valid()) return 3;
  std::cout<<record.ssid<<"\n"<<record.password<<"\n"<<record.address<<"\n"<<record.mask<<"\n"<<record.gateway<<"\n"<<record.group<<"\n";
}
