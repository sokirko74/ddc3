/*--------------------------------------------------------------------------
 * File: ddcLocale.h
 * Author: Bryan Jurish <jurish@uni-potsdam.de>
 * Description: locale interface
 *--------------------------------------------------------------------------*/

/*
    ddcLocale.h
   locale functions
*/

#ifndef _DDC_LOCALE_H
#define _DDC_LOCALE_H

#include <locale.h>
#include <string>
#include "nlp_base/common/utilit.h"   // MorphLanguageEnum, MakeUpperUtf8()

// sentinel indicating whether current process has initialized the locale
extern bool ddcLocaleInitialized;

// initialize the locale from current environment if not already initialized
extern void ddcInitLocale(void);

// convert a std::string in current locale's character set to a std::wstring
// (requires setlocale(LC_CTYPE,"whatever"))
std::wstring string2wstring(const std::string &src);

// convert a std::wstring to a std::string in current locale's character set
// (requires setlocale(LC_CTYPE,"whatever"))
std::string wstring2string(const std::wstring &src);

// convert a std::wstring to upper-case 
std::wstring wstoupper(const std::wstring &ws);

// convert a std::wstring to lower-case 
std::wstring wstolower(const std::wstring &ws);

// convert a std::string to upper-case according to current locale (implicit conversion to and from wstring)
std::string stoupper(const std::string &s);

// convert a std::string to lower-case according to current locale (implicit conversion to and from string)
std::string stolower(const std::string &s);

// ddc case conversion of a utf-8 word in the corpus language (nlp_base MakeUpperUtf8()/MakeLowerUtf8(), Unicode;
// the language is not used)
std::string& ddcMakeUpper(std::string& word, MorphLanguageEnum langua);
std::string& ddcMakeLower(std::string& word, MorphLanguageEnum langua);
// in-place variant for a 0-terminated buffer (the result must not be longer than the input)
char* ddcMakeUpper(char* word, MorphLanguageEnum langua);

#endif //_DDC_LOCALE_H
