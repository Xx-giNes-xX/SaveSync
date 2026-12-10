import 'package:flutter/material.dart';

import 'screens/home_screen.dart';

void main() {
  runApp(const SaveSyncMobileApp());
}

class SaveSyncMobileApp extends StatelessWidget {
  const SaveSyncMobileApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'SaveSync',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF0284C7),
          brightness: Brightness.dark,
        ),
        useMaterial3: true,
      ),
      home: const HomeScreen(),
    );
  }
}
