#include "TermExpander.h"
#include "UrlFetch.h"
#include "ConcCommon.h"
#include "CommonLib/ddcString.h"
#include <stdlib.h>
#include <wctype.h>
#include <algorithm> //-- for std::min
#include "CommonLib/ddcExpc.h"
#include "CommonLib/ddcLocale.h"

using namespace std;

//======================================================================
// CTermExpander

//--------------------------------------------------------------
CTermExpander *CTermExpander::mapClone(map<CTermExpander *, CTermExpander *> &xlate) const {
    map<CTermExpander*,CTermExpander*>::const_iterator vali = xlate.find((CTermExpander*)this);
    if (vali != xlate.end()) return vali->second;

    CTermExpander *that = this->clone(xlate);
    xlate[(CTermExpander*)this] = that;
    return that;
}

//--------------------------------------------------------------
string CTermExpander::configString(void) const {
    return m_Label + " " + m_Class + " " + m_Param;
}

//--------------------------------------------------------------
void CTermExpander::expand(const string &src, set<string> &dst) {
    set<string> ssrc;
    ssrc.insert(src);
    this->expand(ssrc,dst);
}

//--------------------------------------------------------------
void CTermExpander::expand(const set<string> &src, set<string> &dst) {
    throw CDDCExpc(errOther, "abstract method CTermExpander::expand() called for expander `%s' of class `%s'",
                m_Label.c_str(), m_Class.c_str());
}

//======================================================================
// TxId

//--------------------------------------------------------------
void TxId::expand(const set<string> &src, set<string> &dst) {
    dst = src;
}


//======================================================================
// TxChain

//--------------------------------------------------------------
CTermExpander *TxChain::clone(map<CTermExpander *, CTermExpander *> &xlate) const {
    TxChain *that = new TxChain(m_Label,m_Param);
    for (TxList::const_iterator li=m_Chain.begin(); li != m_Chain.end(); ++li) {
        that->m_Chain.push_back( (*li)->mapClone(xlate) );
    }
    return that;
}

//--------------------------------------------------------------
void TxChain::append(TxList &txl) {
    m_Chain.reserve(m_Chain.size()+txl.size());
    m_Chain.insert(m_Chain.end(), txl.begin(), txl.end());
}

//--------------------------------------------------------------
void TxChain::append(TxChain &txc) {
    append(txc.m_Chain);
}

//--------------------------------------------------------------
void TxChain::append(CTermExpander *tx) {
    if (tx==NULL) return;
    if (tx->m_Class == "Chain")
        append( ((TxChain*)tx)->m_Chain );
    else
        m_Chain.push_back(tx);
}

//--------------------------------------------------------------
string TxChain::chainString(const string &joinstr) {
    string s;
    for (TxList::const_iterator li=m_Chain.begin(); li != m_Chain.end(); li++) {
        if (!s.empty()) s += joinstr;
        s += (*li)->m_Label;
    }
    return s;
}

//--------------------------------------------------------------
void TxChain::expand(const set<string> &src, set<string> &dst) {
    set<string> tmp(src);
    for (TxList::const_iterator ci=m_Chain.begin(); ci!=m_Chain.end(); ci++) {
        (*ci)->expand(tmp,dst);
        swap(tmp,dst);
    }
    swap(tmp,dst);
}

//======================================================================
// TxLang

//--------------------------------------------------------------
TxLang::TxLang(const string &cls, const string &label, const string& param)
    : CTermExpander(cls, label, param), m_Lang(morphGeneric) {
    setLanguage(param);
}

//--------------------------------------------------------------
void TxLang::setLanguage(MorphLanguageEnum lang) {
    m_Lang = lang;
    m_Param = GetStringByLanguage(m_Lang);
}

//--------------------------------------------------------------
void TxLang::setLanguage(const string &lang) {
    string lang_(lang);
    Trim(lang_);
    if (lang_.empty()) {
        this->setLanguage(morphGeneric);
        return;
    }
    if (!GetLanguageByString(lang_, m_Lang)) {
        this->setLanguage(morphUnknown);
        throw CDDCExpc(errProcessMorphology, "unsupported language `%s'", lang.c_str());
    }
}

//======================================================================
// utf-8 helpers

// the first character in upper case
static string UpperFirstLetterUtf8(const string& s) {
    wstring w = utf8_to_wstring(s);
    if (w.empty()) return s;
    w[0] = (wchar_t)toupper_utf32((uint32_t)w[0]);
    return wstring_to_utf8(w);
}

// the first character is a lowercase letter
static bool FirstLetterIsLowerUtf8(const string& s) {
    wstring w = utf8_to_wstring(s);
    return !w.empty() && toupper_utf32((uint32_t)w[0]) != (uint32_t)w[0];
}

//======================================================================
// TxMorph

//--------------------------------------------------------------
// + hacked version of GetWordForms() from QueryNode.cpp
void TxMorph::expand(const set<string> &src, set<string> &dst) {
    dst = src;
    if (src.empty()) return;
    if (m_Lang == morphUnknown) return;

    const CLemmatizer* pLemmatizer = GetLemmatizerByLanguage(m_Lang);
    if (!pLemmatizer) return;

    for (set<string>::const_iterator si = src.begin(); si != src.end(); si++) {
        const string& w = *si;
        vector<CFormInfo> Paradigms;
        if (w.empty())
            continue;
        const bool bCapital = IsMorphAlphabetCapital(w, m_Lang);   //-- an uppercase letter of the morphology alphabet
        try {
            if (!pLemmatizer->CreateParadigmCollectionUtf8(false, w, true, Paradigms))
                continue;   //-- a character outside the alphabet of the morphology
        }
        catch (...) {
            throw CDDCExpc(errProcessMorphology, Format("TxMorph::expand(): morphology crashed for `%s'", w.c_str()));
        }

        // adopt all paradigms
        for (vector<CFormInfo>::const_iterator pi=Paradigms.begin(); pi!=Paradigms.end(); pi++) {
            const CFormInfo& F = *pi;
            //  print all forms of one paradigm
            for (int j = 0; j < F.GetCount(); j++) {
                string form = F.GetWordFormUtf8(j);
                MakeLowerUtf8(form);
                // set the case of the first letter of "form" equal to the case of the first letter of "*w"
                if (bCapital)
                    form = UpperFirstLetterUtf8(form);
                dst.insert(form);
            }
        }
    }
}

//======================================================================
// TxToLower

void TxToLower::expand(const set<string> &src, set<string> &dst) {
    dst.clear();
    for (set<string>::const_iterator si = src.begin(); si != src.end(); si++) {
        if (si->empty())  continue;
        string dq(*si);
        ddcMakeLower(dq,m_Lang);
        dst.insert(dq);
    }
}

//======================================================================
// TxToUpper

void TxToUpper::expand(const set<string> &src, set<string> &dst) {
    dst.clear();
    for (set<string>::const_iterator si = src.begin(); si != src.end(); si++) {
        if (si->empty())  continue;
        string dq(*si);
        ddcMakeUpper(dq,m_Lang);
        dst.insert(dq);
    }
}

//======================================================================
// TxCase

//--------------------------------------------------------------
// + hacked version of AddFormsWithDifferentRegisters() from QueryNode.cpp
void TxCase::expand(const set<string> &src, set<string> &dst) {
    dst.clear();
    for (set<string>::const_iterator si = src.begin(); si != src.end(); si++) {
        const string& q = *si;
        if (q.empty())  continue;
        dst.insert(q);

        if (m_Lang == morphGeneric) {
            //-- new: generic conversion using current locale
            wstring ws = string2wstring(q);
            if (iswlower(ws[0])) {
                //-- ab->Ab, aB->AB
                wstring ws_u(ws);
                ws_u[0] = towupper(ws_u[0]);
                dst.insert(wstring2string(ws_u));
            } else {
                //-- (AB|Ab)->ab
                dst.insert(wstring2string(wstolower(ws)));
            }
            //-- (AB|Ab|aB|ab)->AB
            dst.insert(wstring2string(wstoupper(ws)));
            continue;
        }

        if (FirstLetterIsLowerUtf8(q)) {
            //-- ab->Ab, aB->AB
            dst.insert(UpperFirstLetterUtf8(q));
        } else {
            string lwr = q;
            ddcMakeLower(lwr, m_Lang);
            dst.insert(lwr);
        };
        string upr = q;
        ddcMakeUpper(upr, m_Lang);
        dst.insert(upr);
    }
}

//======================================================================
// TxCab

//--------------------------------------------------------------
CTermExpander *TxCab::clone(map<CTermExpander *, CTermExpander *> &xlate) const {
    TxCab* that = new TxCab(m_Label, m_Param, m_Debug, m_MapMode);
    that->compile();
    return (CTermExpander*)that;
}

//--------------------------------------------------------------
void TxCab::compile(void) {
    //-- parse parameters
    vector<string> params = stringSplit(m_Param.c_str(), " \t\r\n");
    m_UrlBase.clear();
    m_Timeout = 5;
    if (params.size() > 0) {
        m_UrlBase = params[0];
        if (*m_UrlBase.rbegin() != '=')
            m_UrlBase += "&qd="; //-- compatibility hack for versions < 2.0.5
    }
    if (params.size() > 1) {
        m_Timeout = strtol(params[1].c_str(), NULL, 0);
    }
    if (params.size() > 2) {
        m_Debug = strtol(params[2].c_str(), NULL, 0);
    }
    if (params.size() > 3) {
        m_MapMode = strtol(params[3].c_str(), NULL, 0);
    }

    if (m_Debug) {
        string unixPath, requestUrl;
        if (ParseUnixSocketUrl(m_UrlBase, unixPath, requestUrl)) {
            ddcLogDebug(Format("TxCab::expand[%s]: detected UNIX socket URL: %s", m_Label.c_str(), m_UrlBase.c_str()));
            ddcLogDebug(Format("TxCab::expand[%s]: -> UNIX socket path: %s", m_Label.c_str(), unixPath.c_str()));
            ddcLogDebug(Format("TxCab::expand[%s]: -> request URL: %s", m_Label.c_str(), requestUrl.c_str()));
        }
    }
}

//--------------------------------------------------------------
void TxCab::expand(const set<string> &src, set<string> &dst) {
    if (!m_MapMode)
        dst = src;          //-- union-mode (default): always include identity expansions
    else
        dst.clear();        //-- map-mode: output terms must occur explicitly in the query response


    //-- construct query url
    string url(m_UrlBase);
    for (set<string>::const_iterator si=src.begin(); si != src.end(); si++) {
        url += escapeUrlString(*si) + "%0A";
    }

    //-- low-level query
    string response, errorStr;
    if (!FetchUrl(url, m_Timeout, response, errorStr) || response.empty()) {
        //-- query failed: silently do identity expansion
        ddcLogWarn(Format("TxCab::expand(%s) failed: %s", url.c_str(), errorStr.c_str()));
        if (m_MapMode) dst = src; //-- fallback to literal search in map mode
        return;
    }

    //-- parse response
    StringTokenizer rtok(response.c_str(), "\t\r\n");
    while (rtok()) {
        dst.insert(rtok.val());
    }
}

//======================================================================
// TxCabMap

//--------------------------------------------------------------
CTermExpander *TxCabMap::clone(map<CTermExpander *, CTermExpander *> &xlate) const {
    TxCab* that = new TxCabMap(m_Label, m_Param, m_Debug, m_MapMode);
    that->compile();
    return (CTermExpander*)that;
}

//======================================================================
// TxDispatcher

//--------------------------------------------------------------
TxDispatcher *TxDispatcher::clone() const {
    map<CTermExpander*,CTermExpander*> xlate;
    TxDispatcher *that = new TxDispatcher(*this);
  
    for (TxMap::iterator xi=that->m_tx.begin(); xi!=that->m_tx.end(); ++xi) {
        xi->second = xi->second->mapClone(xlate);
    }
    that->m_txlist = m_txlist;
    return that;
}

//--------------------------------------------------------------
TxDispatcher::~TxDispatcher(void) {
    clear(true);
}

//--------------------------------------------------------------
void TxDispatcher::clear(bool doDelete) {
    if (doDelete) {
        for (TxMap::iterator txi=m_tx.begin(); txi != m_tx.end(); txi++) {
            if (txi->second != NULL)
                delete txi->second;
        }
    }
    m_tx.clear();
    m_txlist.clear();
}

//--------------------------------------------------------------
void TxDispatcher::ensureDefaultExpanders(MorphLanguageEnum mlang, MorphLanguageEnum clang, bool doInfl, bool doCase) {
    if (!get("id"))   insert(new TxId("id"));
    if (!get("null")) insert(new TxId("null"));
    if (!get("infl")) {
        if (mlang==morphUnknown || mlang==morphGeneric) {
            insert(new TxId("infl")); //-- dummy morphology
        } else {
            insert(new TxMorph("infl",GetStringByLanguage(mlang)));
            if (clang==morphUnknown) clang=mlang; //-- default case language
        }
    }
    if (!get("case"))
        insert(new TxCase("case",GetStringByLanguage(clang)));

    if (!get("Token")) {
        TxChain *def = new TxChain("Token");
        if (doInfl)
            def->append(get("infl"));
        if (doCase)
            def->append(get("case"));
        insert(def);
    }
}

//--------------------------------------------------------------
CTermExpander *TxDispatcher::addExpander(const string &spec) {
    string txclass, txlabel, txparam;
    parseTermExpanderSpec(spec, txclass, txlabel, txparam);

    CTermExpander *tx = newTermExpander(txclass,txlabel,txparam);
    //-- compile chains
    if (tx->m_Class == "Chain") {
        vector<string> clabels = stringSplit(txparam.c_str(), " \t\r\n");
        TxChain tmp = getChain(clabels);
        swap(((TxChain*)tx)->m_Chain, tmp.m_Chain);
    }

    insert(tx);
    return tx;
}

//--------------------------------------------------------------
void TxDispatcher::compile(void) {
    for (TxMap::iterator txi=m_tx.begin(); txi != m_tx.end(); txi++) {
        txi->second->compile();
    }
}

//--------------------------------------------------------------
string TxDispatcher::configString(const string &prefix) const {
    string out;
    for (list<string>::const_iterator li=m_txlist.begin(); li != m_txlist.end(); ++li) {
        const CTermExpander *tx = get(*li);
        assert(tx != NULL);
        out += prefix + tx->configString();
        if (out[out.size()-1] != '\n') out.push_back('\n');
    }
    return out;
}

//--------------------------------------------------------------
void TxDispatcher::insert(const string &label, CTermExpander *tx)
{
#if 0
    //-- old
    remove(label);
    tx->m_Label = label;
    m_tx[label] = tx;
    m_txlist.push_back(label);
#else
    //-- remove but leave order
    TxMap::iterator mi = m_tx.find(label);
    if (mi != m_tx.end()) {
        if (mi->second != NULL) delete mi->second;
        m_tx.erase(mi);
        //m_txlist.remove(label);
    } else {
        m_txlist.remove(label);
        m_txlist.push_back(label);
    }
    tx->m_Label = label;
    m_tx[label] = tx;
#endif
}

//--------------------------------------------------------------
void TxDispatcher::insert(CTermExpander *tx) {
    if (tx==NULL) return;
    insert(tx->m_Label, tx);
}

//--------------------------------------------------------------
void TxDispatcher::remove(const string &label) {
    TxMap::iterator mi = m_tx.find(label);
    if (mi != m_tx.end()) {
        if (mi->second != NULL) delete mi->second;
        m_tx.erase(mi);
        m_txlist.remove(label);
    }
}

//--------------------------------------------------------------
CTermExpander *TxDispatcher::get(const string &label) const {
    TxMap::const_iterator mi = m_tx.find(label);
    if (mi == m_tx.end()) return NULL;
    return mi->second;
}

//--------------------------------------------------------------
TxChain TxDispatcher::getChain(const vector<string> &labels) {
    TxChain chain("(user)");
    chain.m_Chain.reserve(labels.size());
    for (vector<string>::const_iterator li=labels.begin(); li!=labels.end(); li++) {
        CTermExpander *tx = get(*li);
        if (tx == NULL)
            throw CDDCExpc(errRuntime, "TxDispatcher::getList(): unknown term expander label `%s'", li->c_str());
        chain.append(tx);
    }
    chain.m_Param = string("|") + chain.chainString();
    return chain;
}

//--------------------------------------------------------------
TxChain TxDispatcher::getChain(const string &spec) {
    vector<string> labels = stringSplit(spec.c_str(), " \t\r\n|");
    return getChain(labels);
}



//======================================================================
// Utilities

//--------------------------------------------------------------
void parseTermExpanderSpec(const string &spec, string &txclass, string &txlabel, string &txparam) {
    txclass.clear();
    txlabel.clear();
    txparam.clear();

    const char *delims = " \t\r\n";
    StringTokenizer stok(spec.c_str(), delims);

    if (!stok.has_next()) return;
    txlabel = stok.next_token();

    if (!stok.has_next()) {
        txclass = txlabel;
        return;
    }
    txclass = stok.next_token();

    txparam = stok.get_rest();
    return;
}

//--------------------------------------------------------------
CTermExpander *newTermExpander(const string &class_, const string &label, const string &param) {
    string cls(class_);
    Trim(cls);
    EngMakeLower(cls); //-- class-names are all ASCII, so this is safe(-ish)
    //cls = stolower(cls);
    if (cls.empty() || cls=="id" || cls=="null")  { return new TxId(label,param); }
    else if (cls=="chain")                        { return new TxChain(label,param); }
    else if (cls=="morph" || cls=="infl")         { return new TxMorph(label,param); }
    else if (cls=="case")                         { return new TxCase(label,param); }
    else if (cls=="tolower" || cls=="lc")         { return new TxToLower(label,param); }
    else if (cls=="toupper" || cls=="uc")         { return new TxToUpper(label,param); }
    else if (cls=="cab")                          { return new TxCab(label,param); }
    else if (cls=="cabmap")                       { return new TxCabMap(label,param); }

    throw CDDCExpc(errLogic, "unknown TermExpander class `%s'", class_.c_str());
    return NULL;
}
