// Morphan.cpp : Implementation of CMorphan

#include "CommonLib/Network.h"
#include "Morphan.h"


using namespace std;

const int ParagigmGroupsCount = 45;
const string  ParagigmGroups [ParagigmGroupsCount] = {
    "П ед,мр",
    "П ед,жр",
    "П ед,ср",
    "П мн",
    "П сравн",
    "С ед",
    "С мн",
    "Г нст",
    "Г прш",
    "Г буд",
    "Г пвл",
    "ПРИЧАСТИЕ нст,мр,стр",
    "ПРИЧАСТИЕ нст,жр,стр",
    "ПРИЧАСТИЕ нст,ср,стр",
    "ПРИЧАСТИЕ нст,мн,стр",
    "ПРИЧАСТИЕ прш,мр,стр",
    "ПРИЧАСТИЕ прш,жр,стр",
    "ПРИЧАСТИЕ прш,ср,стр",
    "ПРИЧАСТИЕ прш,мн,стр",
    "ПРИЧАСТИЕ нст,мр,дст",
    "ПРИЧАСТИЕ нст,жр,дст",
    "ПРИЧАСТИЕ нст,ср,дст",
    "ПРИЧАСТИЕ нст,мн,дст",
    "ПРИЧАСТИЕ прш,мр,дст",
    "ПРИЧАСТИЕ прш,жр,дст",
    "ПРИЧАСТИЕ прш,ср,дст",
    "ПРИЧАСТИЕ прш,мн,дст",
    "ЧИСЛ мр",
    "ЧИСЛ жр",
    "ЧИСЛ ср",
    "ЧИСЛ-П ед,мр",
    "ЧИСЛ-П ед,жр",
    "ЧИСЛ-П ед,ср",
    "ЧИСЛ-П мн",
    "МС-П ед,мр",
    "МС-П ед,жр",
    "МС-П ед,ср",
    "МС-П мн",
    "МС ед",
    "МС мн",
    "МС ед,мр",
    "МС ед,жр",
    "МС ед,ср",
    "VBE sg",
    "VBE pl"
};

/////////////////////////////////////////////////////////////////////////////
// CMorphan

string GetGramInfoStr (string GramInfo, MorphLanguageEnum Langua)
{
    const CAgramtab* pGramtab = GetGramtabByLanguage(Langua);
    assert (!GramInfo.empty());
    int POS = pGramtab->GetPartOfSpeech(GramInfo.c_str());
    string Result;
    Result += pGramtab->GetPartOfSpeechStr(POS);
    Result += " ";
    uint64_t grammems = pGramtab->GetAllGrammems(GramInfo.c_str());
    Result += pGramtab->GrammemsToStr(grammems);
    Result += " ";
    return Result;

};

string GetStringByParadigm (const CFormInfo*  piParadigm, MorphLanguageEnum Langua)
{
    string Result = "<TR> <TD>";    
    Result +=  piParadigm->m_bFound ? "+" : "-";
    Result += "</TD><TD>";  

    string TypeAncode = piParadigm->GetCommonAncode();
    if (TypeAncode.empty())
    {
        Result += " Main ";
    }
    else
    {
        const CAgramtab* pGramtab = GetGramtabByLanguage(Langua);
        try {
            uint64_t grammems = pGramtab->GetAllGrammems(TypeAncode.c_str());
            Result += " "+pGramtab->GrammemsToStr(grammems)+ " ";
        }
        catch (...)
        {
            Result += " an exception occurred while getting Common Ancode";
        };

    };

    Result += "</TD><TD>";  
    Result +=  piParadigm->GetWordFormUtf8(0);
    Result += "</TD><TD>";  
    string GramInfo;
    try
    {
        GramInfo = piParadigm->GetSrcAncode();
    } catch(...)
    {
        GramInfo = piParadigm->GetAncode(0);
    }

    if (!GramInfo.empty())
        Result += GetGramInfoStr(GramInfo, Langua);

    Result += "</TD><TD>";  

    if (!piParadigm->m_bFound)
    {
        Result += piParadigm->GetSrcNormUtf8();
    }
    Result += "</TD></TR>"; 
    return Result;
}


bool GetParadigmCollection(string WordFormUtf8, vector<CFormInfo>&  Paradigms, MorphLanguageEnum Langua)
{
    if (WordFormUtf8.empty())
    {
        return false;
    };

    try 
    {
        if (GetLemmatizerByLanguage(Langua) == 0) return false;
        if (!GetLemmatizerByLanguage(Langua)->CreateParadigmCollectionUtf8(false, WordFormUtf8, true, Paradigms))
            return false;   //-- a character outside the alphabet of the morphology
    }
    catch (...)
    {
        return false;;
    };
    return true;


};

struct CFormAndGrammems {
    string m_Form;
    string m_POS;
    uint64_t  m_Grammems;

    bool operator  < (const CFormAndGrammems& X) const
    {
        return m_POS < X.m_POS;

    };

};

struct CFormGroup {
    uint64_t                      m_IntersectGrammems;
    vector<int>    m_FormNos;
};

int GetWidePOS (BYTE POS, uint64_t Grammems, MorphLanguageEnum Langua)
{
    return POS;

};


vector<CFormGroup> GetParadigmByGroups (const vector<CFormAndGrammems>& Forms, MorphLanguageEnum Langua, uint64_t& CommonGrammems)
{
    const CAgramtab* pGramtab = GetGramtabByLanguage(Langua);
    vector<CFormGroup> Results;
    vector<bool> IncludedVector;
    int i=0;

    for (; i < Forms.size(); i++) IncludedVector.push_back(false);

    for (long GroupNo=0; GroupNo < ParagigmGroupsCount; GroupNo++)
    {
        BYTE POS;
        uint64_t Grammems = 0;
        if (!pGramtab->ProcessPOSAndGrammems(ParagigmGroups[GroupNo].c_str(), POS, Grammems)) continue;;
        string strPOS  = pGramtab->GetPartOfSpeechStr(GetWidePOS(POS, Grammems, Langua));
        CFormGroup F;
        F.m_IntersectGrammems =   GetMaxQWORD();
        for (long i=0; i < Forms.size(); i++)
            if (!IncludedVector[i])
                if (Forms[i].m_POS == strPOS)
                    if ( (Grammems & Forms[i].m_Grammems) == Grammems)
                    {
                        int k =0;
                        for (; k < F.m_FormNos.size(); k++)
                            if (Forms[F.m_FormNos[k]].m_Grammems >= Forms[i].m_Grammems)
                                break;
                        F.m_FormNos.insert(F.m_FormNos.begin() + k, i);
                        IncludedVector[i] = true;
                        F.m_IntersectGrammems &=  Forms[i].m_Grammems;
                    };

        if (F.m_FormNos.size() > 0)
            Results.push_back(F);

    };

    CFormGroup LastGroup;
    LastGroup.m_IntersectGrammems = 0;
    for (i = 0; i < Forms.size(); i++)
        if(!IncludedVector[i])
            LastGroup.m_FormNos.push_back(i);

    if (LastGroup.m_FormNos.size() > 0)
        Results.push_back(LastGroup);

    CommonGrammems = GetMaxQWORD();
    for (i=0; i < Forms.size(); i++)

        CommonGrammems &=  Forms[i].m_Grammems;

        

    return Results; 

};

string GetInterfacePOS (string POS)
{
    Trim(POS);
    if (POS == "Г") return "ЛИЧНАЯ ФОРМА";
    if (POS == "С") return "СУЩЕСТВИТЕЛЬНОЕ";
    if (POS == "П") return "ПРИЛАГАТЕЛЬНОЕ";
    if (POS == "МС") return "МЕСТОИМЕНИЕ";
    if (POS == "МС-П") return "МЕСТОИМЕНИЕ-ПРИЛАГАТЕЛЬНОЕ";
    if (POS == "МС-ПРЕДК") return "МЕСТОИМЕНИЕ-ПРЕДИКАТИВ";
    if (POS == "ЧИСЛ") return "ЧИСЛИТЕЛЬНОЕ";
    if (POS == "ЧИСЛ-П") return "ПОРЯДКОВОЕ ЧИСЛИТЕЛЬНОЕ";
    if (POS == "Н") return "НАРЕЧИЕ";
    if (POS == "ПРЕДК") return "ПРЕДИКАТИВ";
    if (POS == "ПРЕДЛ") return "ПРЕДЛОГ";
    if (POS == "МЕЖД") return "МЕЖДОМЕТИЕ";
    if (POS == "ВВОДН") return "ВВОДНОЕ СЛОВО";
    if (POS == "ЧАСТ") return "ЧАСТИЦА";
    if (POS == "КР_ПРИЛ") return "КРАТКОЕ ПРИЛАГАТЕЛЬНОЕ";
    if (POS == "КР_ПРИЧАСТИЕ") return "КРАТКОЕ ПРИЧАСТИЕ";
    return POS;
};


string GetParadigmFromDictionary (CFormInfo* piParadigm, MorphLanguageEnum Langua)
{
    // получаем часть речи
    string Result;
    const CAgramtab* pGramtab = GetGramtabByLanguage(Langua);


        
    // получаем все формы и граммемы в массив FormAndGrammems
    vector<CFormAndGrammems> FormAndGrammems;
    for (int j = 0; j < piParadigm->GetCount(); j++)
    {
        string GramInfo = piParadigm->GetAncode(j);
        for (long i=0; i < GramInfo.length(); i+=2)
        {
            CFormAndGrammems F;
            F.m_Form = piParadigm->GetWordFormUtf8(j);
            BYTE AccentedCharNo = piParadigm->GetAccentedVowel(j);   //-- the number of the character
            if (AccentedCharNo != 255) {
                wstring w = utf8_to_wstring(F.m_Form);
                if (AccentedCharNo < w.length()) {
                    w.insert(AccentedCharNo+1, L"'");
                    F.m_Form = wstring_to_utf8(w);
                }
            }
            F.m_Grammems = pGramtab->GetAllGrammems(GramInfo.substr(i,2).c_str());
            BYTE POS = pGramtab->GetPartOfSpeech(GramInfo.substr(i,2).c_str());
            F.m_POS  = pGramtab->GetPartOfSpeechStr(GetWidePOS(POS, F.m_Grammems, Langua));

            // для сортировки
            if  (F.m_POS == "ИНФИНИТИВ")
                F.m_POS.insert(0, " ");
                          

            FormAndGrammems.push_back(F);
        };
    };
    sort (FormAndGrammems.begin(), FormAndGrammems.end());
    for (int FormNo=0; FormNo < FormAndGrammems.size(); )
    {
        int EndFormNo = FormNo+1;
        for (; EndFormNo< FormAndGrammems.size(); EndFormNo++)
            if (FormAndGrammems[FormNo].m_POS != FormAndGrammems[EndFormNo].m_POS)
                break;
        vector<CFormAndGrammems> FormAndGrammemsPart;
        FormAndGrammemsPart.insert (FormAndGrammemsPart.begin(), FormAndGrammems.begin()+FormNo, FormAndGrammems.begin()+EndFormNo);
        uint64_t CommonGrammems;
        vector<CFormGroup> FormGroups = GetParadigmByGroups(FormAndGrammemsPart, Langua, CommonGrammems);

        Result += "<TABLE BORDER=5>";
        Result +=  "<TR><TD><B>";
        // печатаем Часть речи
        Result += GetInterfacePOS(FormAndGrammems[FormNo].m_POS);
        // печатаем общие граммемы
        Result += " ";
        if (CommonGrammems > 0)
            Result += pGramtab->GrammemsToStr( CommonGrammems );
        Result += "</TD></TR></B>";

                

        // распечатываем
        for (int j = 0; j < FormGroups.size(); j++)
        {
            Result += "<TR><TD><B>";
            Result += pGramtab->GrammemsToStr(FormGroups[j].m_IntersectGrammems & ~CommonGrammems);
            if (Result[Result.length() - 1] == ',') Result[Result.length() - 1] = ' ';
            Result += "</B></TD></TR>\n";
            for (long i=0; i < FormGroups[j].m_FormNos.size(); i++)
            {
                const CFormAndGrammems& F = FormAndGrammems[FormGroups[j].m_FormNos[i] + FormNo];
                Result += "<TR><TD>&nbsp&nbsp&nbsp&nbsp&nbsp&nbsp&nbsp&nbsp&nbsp";
                Result += F.m_Form;
                Result += "</TD><TD><B>";
                // печатаем только те граммемы, которые не вошли в общее  пересечение
                Result += pGramtab->GrammemsToStr( F.m_Grammems & (~(FormGroups[j].m_IntersectGrammems)) & ~CommonGrammems );
                if (Result[Result.length() - 1] == ',') Result[Result.length() - 1] = ' ';
                Result += "\n";
                Result += "</B></TD></TR>";
            };
        };
        Result += "\n";
        Result += "</TABLE>";
        FormNo = EndFormNo;
    };

    return Result;
};


string Lemmatize(string WordForm, MorphLanguageEnum Langua, int& LemmasCount)
{
    vector<CFormInfo>       Paradigms;
    if (!GetParadigmCollection(WordForm, Paradigms, Langua))
    {
        return "Not found";
    };

    LemmasCount = Paradigms.size();

    if (!Paradigms.empty())
    {
        string strResult = "<TABLE BORDER=1 CELLPADDING=10 CELLSPACING=0>";
        strResult += "<TR><TD>Found</TD><TD>Dict ID</TD><TD>Lemma</TD><TD>Grammems</TD></TR>";
        for (long i=0; i < Paradigms.size(); i++)
        {
            strResult += GetStringByParadigm(& (Paradigms[i]), Langua);
        };
        strResult += "</TABLE>";
        return strResult;
    }
    else
    {
        return " <br> not found! <br>";
    }

        
}


string GetParadigm(string WordForm, int LemmaNo, MorphLanguageEnum Langua)
{
    vector<CFormInfo>       piParadigmCollection;
    if (   (!GetParadigmCollection(WordForm, piParadigmCollection, Langua))
           || (LemmaNo >= piParadigmCollection.size())
        )
    {
        return "Not found";
    };
    return  GetParadigmFromDictionary(&piParadigmCollection[LemmaNo], Langua);
}
